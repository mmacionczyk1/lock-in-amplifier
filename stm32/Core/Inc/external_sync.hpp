#ifndef INC_EXTERNAL_SYNC_HPP_
#define INC_EXTERNAL_SYNC_HPP_
#include <cstdint>
#include <cstdbool>

constexpr uint32_t REF_N = 128;

void set_ext_sync_flag(uint8_t flag);
void ref_capture_start(void);
bool calc_fref(float&);
#endif /* INC_EXTERNAL_SYNC_HPP_ */
