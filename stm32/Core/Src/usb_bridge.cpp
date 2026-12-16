#include "usb_bridge.h"
#include "frame_parser.hpp"
#include "FreeRTOS.h"
#include "task.h"

static FrameParser parser;
static TaskHandle_t parser_task = nullptr;

static void usb_parser_task(void*)
{
    for (;;)
    {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        parser.on_received();
    }
}

extern "C"
{
	void usb_bridge_init(void)
	{
		xTaskCreate(usb_parser_task, "USB_Parser", 768, nullptr,
					tskIDLE_PRIORITY + 2, &parser_task);
	}


	void usb_bridge_on_receive(const uint8_t* buf, uint32_t len)
	{
		parser.push_from_isr(buf, len);

		if (parser_task != nullptr)
		{
			BaseType_t woken = pdFALSE;
			vTaskNotifyGiveFromISR(parser_task, &woken);
			portYIELD_FROM_ISR(woken);
		}
	}
} // extern "C"
