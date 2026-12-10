/* Synthetic test fixture; not an FX30 slot mapping or a camera preimage. */
#ifdef FX30_CAMERA_BUILD
#error "The synthetic Lmat fixture is for host tests only"
#endif
#define LOOK_SLOT_VA 0x01329aa8u
static const int16_t look_stock[48 * 6] = {0};
