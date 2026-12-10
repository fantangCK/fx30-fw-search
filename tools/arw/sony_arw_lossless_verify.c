/*
 * Sony ARW lossless-compressed RAW tile decoder used to verify Sony ARW 4.x RAW files.
 *
 * This implements the Huffman-coded lossless compression bitstream used inside Sony's
 * lossless-compressed ARW tiles.  It accumulates a full histogram over every
 * decoded sample; no metadata or pixel values are inferred from TIFF tags.
 *
 * Input tiles are supplied as a manifest of decimal "offset byte_count" lines
 * because TIFF parsing is intentionally left to the Python driver.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define HIST_SIZE 65536
#define LUT_SIZE 65536
#define MAX_COMPONENTS 4

typedef struct {
    const unsigned char *data;
    size_t len;
    size_t pos;
    uint64_t bitbuf;
    int bitcount;
} BitReader;

typedef struct {
    unsigned char lengths[LUT_SIZE];
    unsigned char symbols[LUT_SIZE];
    int present;
} HuffTable;

typedef struct {
    uint64_t samples;
    uint64_t sum;
    unsigned min_value;
    unsigned max_value;
} DecodeStats;

static void fill_to(BitReader *reader, int count) {
    while (reader->bitcount < count && reader->pos < reader->len) {
        reader->bitbuf = (reader->bitbuf << 8) | reader->data[reader->pos++];
        reader->bitcount += 8;
    }
}

static unsigned peek16(BitReader *reader) {
    fill_to(reader, 16);
    if (reader->bitcount >= 16) {
        return (unsigned)((reader->bitbuf >> (reader->bitcount - 16)) & 0xFFFFu);
    }
    if (reader->bitcount == 0) return 0;
    return (unsigned)((reader->bitbuf << (16 - reader->bitcount)) & 0xFFFFu);
}

static int skip_bits(BitReader *reader, int count) {
    fill_to(reader, count);
    if (reader->bitcount < count) return 0;
    reader->bitcount -= count;
    if (reader->bitcount) {
        reader->bitbuf &= ((1ULL << reader->bitcount) - 1ULL);
    } else {
        reader->bitbuf = 0;
    }
    return 1;
}

static int read_bits(BitReader *reader, int count, unsigned *value) {
    if (count == 0) {
        *value = 0;
        return 1;
    }
    fill_to(reader, count);
    if (reader->bitcount < count) return 0;
    *value = (unsigned)((reader->bitbuf >> (reader->bitcount - count)) & ((1u << count) - 1u));
    return skip_bits(reader, count);
}

static int decode_huffman(BitReader *reader, const HuffTable *table, unsigned *symbol) {
    unsigned index = peek16(reader);
    unsigned length = table->lengths[index];
    if (!length || !table->present) return 0;
    if (!skip_bits(reader, (int)length)) return 0;
    *symbol = table->symbols[index];
    return 1;
}

static int decode_jpeg_diff(BitReader *reader, const HuffTable *table, int *diff) {
    unsigned length;
    unsigned bits;
    if (!decode_huffman(reader, table, &length)) return 0;
    if (length == 16) {
        *diff = -32768;
        return 1;
    }
    if (length == 0) {
        *diff = 0;
        return 1;
    }
    if (length > 15 || !read_bits(reader, (int)length, &bits)) return 0;
    int value = (int)bits;
    if ((bits & (1u << (length - 1))) == 0) {
        value -= (int)((1u << length) - 1u);
    }
    *diff = value;
    return 1;
}

static int build_huff_table(const unsigned char *counts, const unsigned char *symbols, HuffTable *table) {
    memset(table, 0, sizeof(*table));
    unsigned code = 0;
    unsigned symbol_index = 0;
    for (int length = 1; length <= 16; length++) {
        for (int n = 0; n < counts[length - 1]; n++) {
            unsigned symbol = symbols[symbol_index++];
            if (length < 16 && code >= (1u << length)) return 0;
            size_t begin = (size_t)code << (16 - length);
            size_t end = (size_t)(code + 1) << (16 - length);
            if (end > LUT_SIZE) return 0;
            for (size_t index = begin; index < end; index++) {
                table->lengths[index] = (unsigned char)length;
                table->symbols[index] = (unsigned char)symbol;
            }
            code++;
        }
        code <<= 1;
    }
    table->present = 1;
    return 1;
}

static int parse_dht(const unsigned char *payload, size_t length, HuffTable tables[4], char *error, size_t error_size) {
    size_t pos = 0;
    while (pos + 17 <= length) {
        unsigned table_id = payload[pos++];
        if (table_id >= 4) {
            snprintf(error, error_size, "unsupported DHT class or table ID");
            return 0;
        }
        const unsigned char *counts = payload + pos;
        pos += 16;
        unsigned total = 0;
        for (int i = 0; i < 16; i++) total += counts[i];
        if (pos + total > length) {
            snprintf(error, error_size, "truncated DHT");
            return 0;
        }
        if (!build_huff_table(counts, payload + pos, &tables[table_id])) {
            snprintf(error, error_size, "invalid DHT canonical table");
            return 0;
        }
        pos += total;
    }
    return 1;
}

static size_t unstuff_entropy(const unsigned char *input, size_t length, unsigned char *output, int *saw_end) {
    size_t out = 0;
    size_t pos = 0;
    *saw_end = 0;
    while (pos < length) {
        unsigned char byte = input[pos];
        if (byte == 0xFF && pos + 1 < length) {
            unsigned char following = input[pos + 1];
            if (following == 0x00) {
                output[out++] = 0xFF;
                pos += 2;
                continue;
            }
            if (following == 0xD9) {
                *saw_end = 1;
                break;
            }
            if (following >= 0xD0 && following <= 0xD7) {
                /* The Sony tiles verified here do not use restart markers.  Treat
                   one as the end of useful entropy rather than silently decoding
                   with the wrong predictor state. */
                break;
            }
        }
        output[out++] = byte;
        pos++;
    }
    return out;
}

static int decode_tile(const unsigned char *tile, size_t tile_length,
                       uint64_t hist[HIST_SIZE], DecodeStats *stats,
                       char *error, size_t error_size) {
    if (tile_length < 8 || tile[0] != 0xFF || tile[1] != 0xD8) {
        snprintf(error, error_size, "missing JPEG SOI");
        return 0;
    }

    size_t pos = 2;
    int have_sof = 0;
    int lossless = 0;
    int precision = 0;
    int height = 0;
    int width = 0;
    int frame_components = 0;
    unsigned char sampling[MAX_COMPONENTS] = {0};
    unsigned char frame_ids[MAX_COMPONENTS] = {0};
    HuffTable *tables = (HuffTable *)calloc(4, sizeof(HuffTable));
    if (!tables) {
        snprintf(error, error_size, "out of memory");
        return 0;
    }
    int restart_interval = 0;
    int scan_components = 0;
    unsigned scan_table_ids[MAX_COMPONENTS] = {0};
    int predictor_selection = 0;
    int point_transform = 0;
    size_t entropy_start = 0;

    while (pos + 4 <= tile_length) {
        if (tile[pos] != 0xFF) {
            snprintf(error, error_size, "JPEG marker expected at %zu", pos);
            free(tables);
            return 0;
        }
        unsigned marker = tile[pos + 1];
        pos += 2;
        if (marker == 0xD8 || marker == 0xD9 || marker == 0x01 || (marker >= 0xD0 && marker <= 0xD7)) {
            continue;
        }
        unsigned segment_length = ((unsigned)tile[pos] << 8) | tile[pos + 1];
        if (segment_length < 2 || pos + segment_length > tile_length) {
            snprintf(error, error_size, "truncated JPEG segment");
            free(tables);
            return 0;
        }
        const unsigned char *payload = tile + pos + 2;
        size_t payload_length = segment_length - 2;
        pos += segment_length;

        if (marker == 0xC0 || marker == 0xC1 || marker == 0xC3) {
            if (payload_length < 6) {
                snprintf(error, error_size, "bad SOF");
                free(tables);
                return 0;
            }
            lossless = marker == 0xC3;
            precision = payload[0];
            height = ((int)payload[1] << 8) | payload[2];
            width = ((int)payload[3] << 8) | payload[4];
            frame_components = payload[5];
            if (frame_components < 1 || frame_components > MAX_COMPONENTS || payload_length < 6 + (size_t)frame_components * 3) {
                snprintf(error, error_size, "unsupported component count %d", frame_components);
                free(tables);
                return 0;
            }
            for (int component = 0; component < frame_components; component++) {
                frame_ids[component] = payload[6 + component * 3];
                sampling[component] = payload[6 + component * 3 + 1];
            }
            have_sof = 1;
        } else if (marker == 0xC4) {
            if (!parse_dht(payload, payload_length, tables, error, error_size)) {
                free(tables);
                return 0;
            }
        } else if (marker == 0xDD) {
            if (payload_length < 2) {
                snprintf(error, error_size, "bad DRI");
                free(tables);
                return 0;
            }
            restart_interval = ((int)payload[0] << 8) | payload[1];
        } else if (marker == 0xDA) {
            if (!have_sof || payload_length < 4) {
                snprintf(error, error_size, "SOS before valid SOF");
                free(tables);
                return 0;
            }
            scan_components = payload[0];
            if (scan_components != frame_components || scan_components < 1 || scan_components > MAX_COMPONENTS ||
                payload_length < 1 + (size_t)scan_components * 2 + 3) {
                snprintf(error, error_size, "unsupported scan layout");
                free(tables);
                return 0;
            }
            for (int component = 0; component < scan_components; component++) {
                unsigned selector = payload[2 + component * 2];
                if (payload[1 + component * 2] != frame_ids[component] || selector >= 0x40) {
                    snprintf(error, error_size, "unsupported scan component or table ID");
                    free(tables);
                    return 0;
                }
                scan_table_ids[component] = selector >> 4;
            }
            predictor_selection = payload[1 + scan_components * 2];
            point_transform = payload[3 + scan_components * 2] & 0x0F;
            entropy_start = pos;
            break;
        }
    }

    if (!entropy_start) {
        snprintf(error, error_size, "SOS not found");
        free(tables);
        return 0;
    }
    if (!lossless) {
        snprintf(error, error_size, "SOF is not lossless JPEG (SOF3)");
        free(tables);
        return 0;
    }
    if (restart_interval != 0) {
        snprintf(error, error_size, "restart intervals are not supported by this verifier");
        free(tables);
        return 0;
    }
    if (point_transform != 0) {
        snprintf(error, error_size, "point-transformed lossless JPEG is not supported");
        free(tables);
        return 0;
    }
    if (precision < 2 || precision > 16 || width <= 0 || height <= 0) {
        snprintf(error, error_size, "unsupported precision or dimensions");
        free(tables);
        return 0;
    }
    for (int component = 0; component < frame_components; component++) {
        if (sampling[component] != 0x11) {
            snprintf(error, error_size, "unsupported sampling factor 0x%02x", sampling[component]);
            free(tables);
            return 0;
        }
        if (!tables[scan_table_ids[component]].present) {
            snprintf(error, error_size, "missing Huffman table %u", scan_table_ids[component]);
            free(tables);
            return 0;
        }
    }

    unsigned char *entropy = (unsigned char *)malloc(tile_length);
    uint16_t *row = (uint16_t *)calloc((size_t)width * scan_components, sizeof(uint16_t));
    uint16_t *previous_row = (uint16_t *)calloc((size_t)width * scan_components, sizeof(uint16_t));
    if (!entropy || !row || !previous_row) {
        snprintf(error, error_size, "out of memory");
        free(entropy);
        free(row);
        free(previous_row);
        free(tables);
        return 0;
    }
    int saw_end = 0;
    size_t entropy_length = unstuff_entropy(tile + entropy_start, tile_length - entropy_start, entropy, &saw_end);
    if (!saw_end) {
        snprintf(error, error_size, "missing EOI or unsupported restart marker");
        free(entropy);
        free(row);
        free(previous_row);
        free(tables);
        return 0;
    }
    BitReader reader = {entropy, entropy_length, 0, 0, 0};

    int initial_prediction = 1 << (precision - 1);
    int vertical_prediction[MAX_COMPONENTS];
    for (int component = 0; component < scan_components; component++) {
        vertical_prediction[component] = initial_prediction;
    }
    const int value_limit = 1 << precision;
    uint64_t tile_samples = 0;

    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            for (int component = 0; component < scan_components; component++) {
                int diff;
                if (!decode_jpeg_diff(&reader, &tables[scan_table_ids[component]], &diff)) {
                    snprintf(error, error_size, "entropy underrun or invalid Huffman code at y=%d x=%d c=%d", y, x, component);
                    free(entropy);
                    free(row);
                    free(previous_row);
                    free(tables);
                    return 0;
                }

                int prediction;
                size_t index = (size_t)x * scan_components + component;
                if (x == 0) {
                    prediction = vertical_prediction[component];
                } else if (y == 0) {
                    prediction = row[index - scan_components];
                } else {
                    int left = row[index - scan_components];
                    int above = previous_row[index];
                    int above_left = previous_row[index - scan_components];
                    switch (predictor_selection) {
                        case 1: prediction = left; break;
                        case 2: prediction = above; break;
                        case 3: prediction = above_left; break;
                        case 4: prediction = left + above - above_left; break;
                        case 5: prediction = left + ((above - above_left) >> 1); break;
                        case 6: prediction = above + ((left - above_left) >> 1); break;
                        case 7: prediction = (left + above) >> 1; break;
                        default:
                            snprintf(error, error_size, "unsupported predictor %d", predictor_selection);
                            free(entropy);
                            free(row);
                            free(previous_row);
                            free(tables);
                            return 0;
                    }
                }

                int value = prediction + diff;
                if (value < 0 || value >= value_limit) {
                    snprintf(error, error_size, "decoded value out of range at y=%d x=%d c=%d", y, x, component);
                    free(entropy);
                    free(row);
                    free(previous_row);
                    free(tables);
                    return 0;
                }
                row[index] = (uint16_t)value;
                hist[value]++;
                stats->samples++;
                stats->sum += (uint64_t)value;
                if (value < (int)stats->min_value) stats->min_value = (unsigned)value;
                if (value > (int)stats->max_value) stats->max_value = (unsigned)value;
                tile_samples++;
                if (x == 0) vertical_prediction[component] = value;
            }
        }
        memcpy(previous_row, row, (size_t)width * scan_components * sizeof(uint16_t));
    }

    uint64_t unread_bits = (uint64_t)reader.bitcount + (uint64_t)(entropy_length - reader.pos) * 8ULL;
    if (tile_samples != (uint64_t)width * height * scan_components || unread_bits >= 8) {
        snprintf(error, error_size, "entropy length mismatch: samples=%llu unread_bits=%llu",
                 (unsigned long long)tile_samples, (unsigned long long)unread_bits);
        free(entropy);
        free(row);
        free(previous_row);
        free(tables);
        return 0;
    }

    free(entropy);
    free(row);
    free(previous_row);
    free(tables);
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: %s input.arw tile_manifest.txt output.hist\n", argv[0]);
        return 2;
    }

    FILE *manifest = fopen(argv[2], "r");
    FILE *input = fopen(argv[1], "rb");
    if (!manifest || !input) {
        perror("open input/manifest");
        if (manifest) fclose(manifest);
        if (input) fclose(input);
        return 2;
    }

    uint64_t *hist = (uint64_t *)calloc(HIST_SIZE, sizeof(uint64_t));
    DecodeStats stats = {0, 0, 0xFFFFu, 0};
    if (!hist) {
        fprintf(stderr, "out of memory\n");
        fclose(manifest);
        fclose(input);
        return 2;
    }

    long long offset;
    long long byte_count;
    unsigned tile_index = 0;
    unsigned tiles_ok = 0;
    char error[256] = {0};
    while (fscanf(manifest, "%lld %lld", &offset, &byte_count) == 2) {
        if (offset < 0 || byte_count <= 0 || byte_count > 1024LL * 1024LL * 1024LL) {
            snprintf(error, sizeof(error), "bad manifest entry %u", tile_index);
            break;
        }
        unsigned char *tile = (unsigned char *)malloc((size_t)byte_count);
        if (!tile) {
            snprintf(error, sizeof(error), "out of memory for tile %u", tile_index);
            break;
        }
        if (fseek(input, (long)offset, SEEK_SET) != 0 ||
            fread(tile, 1, (size_t)byte_count, input) != (size_t)byte_count) {
            snprintf(error, sizeof(error), "cannot read tile %u", tile_index);
            free(tile);
            break;
        }
        if (!decode_tile(tile, (size_t)byte_count, hist, &stats, error, sizeof(error))) {
            char prefix[256];
            snprintf(prefix, sizeof(prefix), "tile %u: %s", tile_index, error);
            snprintf(error, sizeof(error), "%s", prefix);
            free(tile);
            break;
        }
        free(tile);
        tiles_ok++;
        tile_index++;
    }

    fclose(manifest);
    fclose(input);

    if (error[0]) {
        fprintf(stderr, "%s\n", error);
        free(hist);
        return 3;
    }
    if (!tiles_ok) {
        fprintf(stderr, "no tiles decoded\n");
        free(hist);
        return 3;
    }

    FILE *hist_output = fopen(argv[3], "wb");
    if (!hist_output) {
        perror("open histogram output");
        free(hist);
        return 2;
    }
    for (int i = 0; i < HIST_SIZE; i++) {
        uint64_t count = hist[i];
        for (int byte = 0; byte < 8; byte++) {
            fputc((int)((count >> (byte * 8)) & 0xFF), hist_output);
        }
    }
    fclose(hist_output);

    printf("status=ok\n");
    printf("tiles=%u\n", tiles_ok);
    printf("samples=%llu\n", (unsigned long long)stats.samples);
    printf("min=%u\n", stats.min_value);
    printf("max=%u\n", stats.max_value);
    printf("mean=%.6f\n", stats.samples ? (double)stats.sum / (double)stats.samples : 0.0);
    free(hist);
    return 0;
}
