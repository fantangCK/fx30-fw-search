/*
 * Sony ARW2/cRAW block decoder for validation.
 *
 * The bitstream unpacking and pixel ordering replicate dcraw's and LibRaw's
 * sony_arw2_load_raw() implementation.  This is a validation tool, not a
 * copy of LibRaw: the metadata parsing and CLI plumbing are independent.
 *
 * Build (Windows/TDM-GCC):
 *   tools/arw/build_arw_verify_tools.ps1
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define HIST_SIZE 65536

static unsigned sget2le(const unsigned char *s) {
    return (unsigned)s[0] | ((unsigned)s[1] << 8);
}

static unsigned sget4le(const unsigned char *s) {
    return (unsigned)s[0] | ((unsigned)s[1] << 8) |
           ((unsigned)s[2] << 16) | ((unsigned)s[3] << 24);
}

static int parse_int(const char *text, long long *out) {
    char *end = NULL;
    long long value = strtoll(text, &end, 0);
    if (end == text || (end && *end != '\0')) return 0;
    *out = value;
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 11) {
        fprintf(stderr,
                "usage: %s input.arw strip_offset width height "
                "curve0 curve1 curve2 curve3 output.u16 output.hist\n",
                argv[0]);
        return 2;
    }

    long long strip_offset, width_ll, height_ll, curve_raw[4];
    if (!parse_int(argv[2], &strip_offset) ||
        !parse_int(argv[3], &width_ll) ||
        !parse_int(argv[4], &height_ll)) {
        fprintf(stderr, "invalid numeric argument\n");
        return 2;
    }
    for (int i = 0; i < 4; i++) {
        if (!parse_int(argv[5 + i], &curve_raw[i])) {
            fprintf(stderr, "invalid curve argument\n");
            return 2;
        }
    }

    const int width = (int)width_ll;
    const int height = (int)height_ll;
    if (strip_offset < 0 || width <= 0 || height <= 0 || width > 65535 || height > 65535) {
        fprintf(stderr, "invalid dimensions or strip offset\n");
        return 2;
    }
    if ((width % 32) != 0) {
        fprintf(stderr, "width %d is not divisible by 32; ARW2 block layout would be incomplete\n", width);
        return 2;
    }

    unsigned points[6] = {0, 0, 0, 0, 0, 4095};
    for (int i = 0; i < 4; i++) {
        points[i + 1] = (unsigned)((curve_raw[i] >> 2) & 0xFFF);
    }

    uint32_t curve[4096] = {0};
    for (int i = 0; i < 5; i++) {
        for (int j = (int)points[i] + 1; j <= (int)points[i + 1]; j++) {
            curve[j] = curve[j - 1] + (1u << i);
        }
    }

    FILE *input = fopen(argv[1], "rb");
    FILE *raw_output = fopen(argv[9], "wb");
    if (!input || !raw_output) {
        perror("open input/output");
        if (input) fclose(input);
        if (raw_output) fclose(raw_output);
        return 2;
    }
    if (fseek(input, (long)strip_offset, SEEK_SET) != 0) {
        perror("seek strip");
        fclose(input);
        fclose(raw_output);
        return 2;
    }

    unsigned char *data = (unsigned char *)calloc((size_t)width + 1, 1);
    unsigned char *row_bytes = (unsigned char *)malloc((size_t)width * 2);
    uint16_t *out = (uint16_t *)calloc((size_t)width, sizeof(uint16_t));
    uint16_t pix[16];
    uint64_t *hist = (uint64_t *)calloc(HIST_SIZE, sizeof(uint64_t));
    if (!data || !row_bytes || !out || !hist) {
        fprintf(stderr, "out of memory\n");
        fclose(input);
        fclose(raw_output);
        free(data);
        free(row_bytes);
        free(out);
        free(hist);
        return 2;
    }

    uint64_t sample_count = 0;
    uint64_t sample_sum = 0;
    unsigned min_value = 0xFFFF;
    unsigned max_value = 0;

    for (int row = 0; row < height; row++) {
        if (fread(data, 1, (size_t)width, input) != (size_t)width) {
            fprintf(stderr, "short compressed row %d\n", row);
            fclose(input);
            fclose(raw_output);
            free(data);
            free(row_bytes);
            free(out);
            free(hist);
            return 3;
        }

        unsigned char *dp = data;
        for (int col = 0; col < width - 30; dp += 16) {
            unsigned val = sget4le(dp);
            int maxv = (int)(val & 0x7FF);
            int minv = (int)((val >> 11) & 0x7FF);
            int imax = (int)((val >> 22) & 0x0F);
            int imin = (int)((val >> 26) & 0x0F);
            int sh = 0;
            while (sh < 4 && (0x80 << sh) <= maxv - minv) sh++;

            for (int bit = 30, i = 0; i < 16; i++) {
                if (i == imax) {
                    pix[i] = (uint16_t)maxv;
                } else if (i == imin) {
                    pix[i] = (uint16_t)minv;
                } else {
                    unsigned delta = (sget2le(dp + (bit >> 3)) >> (bit & 7)) & 0x7F;
                    unsigned value = (delta << sh) + (unsigned)minv;
                    pix[i] = (uint16_t)(value > 0x7FF ? 0x7FF : value);
                    bit += 7;
                }
            }

            for (int i = 0; i < 16; i++, col += 2) {
                uint32_t value = curve[(unsigned)pix[i] << 1];
                if (value > 0xFFFF) value = 0xFFFF;
                out[col] = (uint16_t)value;
                hist[value]++;
                sample_count++;
                sample_sum += value;
                if (value < min_value) min_value = value;
                if (value > max_value) max_value = value;
            }
            col -= (col & 1) ? 1 : 31;
        }

        for (int col = 0; col < width; col++) {
            row_bytes[col * 2] = (unsigned char)(out[col] & 0xFF);
            row_bytes[col * 2 + 1] = (unsigned char)(out[col] >> 8);
        }
        if (fwrite(row_bytes, 2, (size_t)width, raw_output) != (size_t)width) {
            fprintf(stderr, "failed writing raw row %d\n", row);
            fclose(input);
            fclose(raw_output);
            free(data);
            free(row_bytes);
            free(out);
            free(hist);
            return 4;
        }
    }

    FILE *hist_output = fopen(argv[10], "wb");
    if (!hist_output) {
        perror("open histogram output");
        fclose(input);
        fclose(raw_output);
        free(data);
        free(row_bytes);
        free(out);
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
    printf("samples=%llu\n", (unsigned long long)sample_count);
    printf("min=%u\n", min_value);
    printf("max=%u\n", max_value);
    printf("mean=%.6f\n", sample_count ? (double)sample_sum / (double)sample_count : 0.0);
    printf("curve0=%u\ncurve1=%u\ncurve2=%u\ncurve3=%u\ncurve4=%u\ncurve5=%u\n",
           points[0], points[1], points[2], points[3], points[4], points[5]);

    fclose(input);
    fclose(raw_output);
    free(data);
    free(row_bytes);
    free(out);
    free(hist);
    return 0;
}
