#include "dsp_task.hpp"
#include "acquisition.hpp"
#include "task.h"
#include "usbd_cdc_if.h"
#include <cmath>
#include "calibration.hpp"
#include "config_util.hpp"
#include "external_sync.hpp"

calibration cal;

static void process_dsp_block(const RawMeasBlock& block)
{
	XY c;
	if (cal.process_block(block, c)) return;

	float amp = hypotf(c.x, c.y);
	float ph  = 180.0f + 180.0f * atan2f(-c.y, c.x) / 3.14159265359f;
	static char usb_tx_buffer[32];
	int written = snprintf(usb_tx_buffer, sizeof(usb_tx_buffer), "%lu %lu\r\n",
	        (unsigned long)(amp * 1e6f),
	        (unsigned long)(ph * 100.0f));
    if (written > 0)
    {
        CDC_Transmit_FS(reinterpret_cast<uint8_t*>(usb_tx_buffer), static_cast<uint16_t>(written));
    }


    //float fref = calc_fref();

}

void dsp_task(void* pvParameters)
{
    (void)pvParameters;
    QueueHandle_t queue = get_raw_queue();
    RawMeasBlock block;
    if (queue == nullptr) return;

    for (;;)
    {
        if (xQueueReceive(queue, &block, portMAX_DELAY) == pdTRUE)
        {
			process_dsp_block(block);

        }
    }
}

void init_dsp_task(void)
{
    xTaskCreate(dsp_task, "DSPTask", 1024, nullptr, configMAX_PRIORITIES - 2, nullptr);
}

