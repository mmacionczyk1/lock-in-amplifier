#ifndef INC_USB_BRIDGE_H_
#define INC_USB_BRIDGE_H_

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

void usb_bridge_on_receive(const uint8_t* buf, uint32_t len);
void usb_bridge_init(void);

#ifdef __cplusplus
}
#endif

#endif /* INC_USB_BRIDGE_H_ */

