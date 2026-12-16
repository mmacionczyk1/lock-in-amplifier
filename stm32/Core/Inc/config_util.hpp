#ifndef INC_CONFIG_UTIL_HPP_
#define INC_CONFIG_UTIL_HPP_
#include "stm32g4xx.h"
#include "meas_config.hpp"


typedef struct
{
    uint32_t psc_enum;
    float ratio;
} HRTIM_Prescaler_Entry;


void update_hrtim_timer_c_freq(HRTIM_HandleTypeDef *hhrtim, uint32_t hr_psc, uint32_t hr_period, uint32_t hr_rep);
void update_hrtim_timer_c_freq(HRTIM_HandleTypeDef *hhrtim, const MeasurementConfig& config);

void calc_arr_psc(uint32_t* psc, uint32_t* arr, const MeasurementConfig& config);
void start_output();
void setup_apply_config(const MeasurementConfig& config);
#endif /* INC_CONFIG_UTIL_HPP_ */
