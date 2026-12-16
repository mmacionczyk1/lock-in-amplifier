#include "config_util.hpp"
#include "main.h"
#include <cstddef>
#include <cmath>
#include "signal_output.hpp"
#include "FreeRTOS.h"
#include "task.h"

extern TIM_HandleTypeDef htim3;
extern TIM_HandleTypeDef htim6;
extern TIM_HandleTypeDef htim7;
extern HRTIM_HandleTypeDef hhrtim1;
extern OPAMP_HandleTypeDef hopamp3;
extern DAC_HandleTypeDef hdac3;



extern const HRTIM_Prescaler_Entry hrtim_prescaler_table[] = {
    { HRTIM_PRESCALERRATIO_MUL32, 32.0f },
    { HRTIM_PRESCALERRATIO_MUL16, 16.0f },
    { HRTIM_PRESCALERRATIO_MUL8,   8.0f },
    { HRTIM_PRESCALERRATIO_MUL4,   4.0f },
    { HRTIM_PRESCALERRATIO_MUL2,   2.0f },
    { HRTIM_PRESCALERRATIO_DIV1,   1.0f },
    { HRTIM_PRESCALERRATIO_DIV2,   0.5f },
    { HRTIM_PRESCALERRATIO_DIV4,  0.25f }
};


struct OutputTiming
{
    uint32_t psc, arr;
    double f_actual;
    uint32_t hr_psc, hr_period, hr_rep;   // HRTIM C
};

uint8_t gen_mixer_sync_on = 0;


constexpr uint8_t HRTIM_PRESCALER_COUNT = (sizeof(hrtim_prescaler_table) / sizeof(hrtim_prescaler_table[0]));

static MeasurementExcitation current_excitation = MeasurementExcitation::NO_EXCITATION;


static void resync_outputs()
{
    HAL_TIM_Base_Stop(&htim6);
    HAL_TIM_Base_Stop(&htim7);
    HAL_HRTIM_WaveformCountStop(&hhrtim1, HRTIM_TIMERID_TIMER_C);

    HAL_DAC_Stop_DMA(&hdac3, DAC_CHANNEL_2);
    HAL_DAC_Start_DMA(&hdac3, DAC_CHANNEL_2, signal_output_get_sine_lut(), SINE_LUT_LENGTH, DAC_ALIGN_12B_R);

    __HAL_TIM_SET_COUNTER(&htim6, 0);
    __HAL_TIM_SET_COUNTER(&htim7, 0);
    hhrtim1.Instance->sTimerxRegs[HRTIM_TIMERINDEX_TIMER_C].CNTxR = 0;

    taskENTER_CRITICAL();
    HAL_TIM_Base_Start(&htim6);
    HAL_TIM_Base_Start(&htim7);
    HAL_HRTIM_WaveformCountStart(&hhrtim1, HRTIM_TIMERID_TIMER_C);
    taskEXIT_CRITICAL();
}

static void calc_hrtim_params(uint32_t *out_psc_enum, uint32_t *out_period, uint32_t *out_rep, double freq_target)
{
    if (freq_target < 1.0) freq_target = 1.0;

    for (size_t i = 0; i < HRTIM_PRESCALER_COUNT; i++)
    {
        float ratio = hrtim_prescaler_table[i].ratio;
        float f_cnt = HRTIM_CLOCK_F * ratio;

        uint32_t pmin, pmax;
        if      (ratio >= 32.0f) { pmin = 0x60; pmax = 0xFFDF; }
        else if (ratio >= 16.0f) { pmin = 0x30; pmax = 0xFFEF; }
        else if (ratio >=  8.0f) { pmin = 0x18; pmax = 0xFFF7; }
        else if (ratio >=  4.0f) { pmin = 0x0C; pmax = 0xFFFB; }
        else if (ratio >=  2.0f) { pmin = 0x06; pmax = 0xFFFD; }
        else                     { pmin = 0x03; pmax = 0xFFFF; }

        double period_raw = f_cnt / freq_target;
        bool last = (i == HRTIM_PRESCALER_COUNT - 1);

        if (period_raw <= (float)pmax || last)
        {
            uint32_t period = (uint32_t)(period_raw + 0.5f);
            if (period < pmin) period = pmin;
            if (period > pmax) period = pmax;

            *out_psc_enum = hrtim_prescaler_table[i].psc_enum;
            *out_period   = period;
            *out_rep      = 0;
            return;
        }
    }
}
void update_hrtim_timer_c_freq(HRTIM_HandleTypeDef *hhrtim, uint32_t hr_psc, uint32_t hr_period, uint32_t hr_rep)
{
	uint32_t cmp1 = 0;
	uint32_t cmp2 = hr_period / 2U;
	uint32_t cmp3 = hr_period / 4U;
	uint32_t cmp4 = (3U * hr_period) / 4U;


	__HAL_HRTIM_SETCLOCKPRESCALER(hhrtim, HRTIM_TIMERINDEX_TIMER_C, hr_psc);


	__HAL_HRTIM_SETPERIOD(hhrtim, HRTIM_TIMERINDEX_TIMER_C, hr_period);
	hhrtim->Instance->sTimerxRegs[HRTIM_TIMERINDEX_TIMER_C].REPxR = hr_rep;

	__HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_1, cmp1);
	__HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_2, cmp2);
	__HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_3, cmp3);
	__HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_4, cmp4);

	HAL_HRTIM_SoftwareUpdate(hhrtim, HRTIM_TIMERUPDATE_C);
}


void update_hrtim_timer_c_freq(HRTIM_HandleTypeDef *hhrtim, const MeasurementConfig& config)
{
    float target_f = config.freq_output;

    uint32_t psc_enum, period, rep;
    calc_hrtim_params(&psc_enum, &period, &rep, target_f);

    uint32_t cmp1 = 0;
    uint32_t cmp2 = period / 2U;
    uint32_t cmp3 = period / 4U;
	uint32_t cmp4 = (3U * period) / 4U;


	__HAL_HRTIM_SETCLOCKPRESCALER(hhrtim, HRTIM_TIMERINDEX_TIMER_C, psc_enum);


    __HAL_HRTIM_SETPERIOD(hhrtim, HRTIM_TIMERINDEX_TIMER_C, period);
    hhrtim->Instance->sTimerxRegs[HRTIM_TIMERINDEX_TIMER_C].REPxR = rep;

    __HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_1, cmp1);
    __HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_2, cmp2);
    __HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_3, cmp3);
	__HAL_HRTIM_SETCOMPARE(hhrtim, HRTIM_TIMERINDEX_TIMER_C, HRTIM_COMPAREUNIT_4, cmp4);

    HAL_HRTIM_SoftwareUpdate(hhrtim, HRTIM_TIMERUPDATE_C);
}


void calc_arr_psc(uint32_t* psc, uint32_t* arr, const MeasurementConfig& config)
{
	// 1. Obliczenie docelowej częstotliwości taktu timera
	    float multiplier = (config.excitation == MeasurementExcitation::PWM)
	                        ? 1.0f
	                        : (float)SINE_LUT_LENGTH;

	    float target_timer_f = config.freq_output * multiplier;

	    // Zabezpieczenie przed wartościami nieprawidłowymi lub dzieleniem przez 0
	    if (target_timer_f <= 0.0f)
	    {
	        *psc = 0;
	        *arr = 65535;
	        return;
	    }

	    // 2. Wymagany całkowity dzielnik częstotliwości: (PSC + 1) * (ARR + 1)
	    float total_div = (float)TIM7_CLOCK_F / target_timer_f;

	    // Maksymalna wartość dla rejestru 16-bitowego (0..65535 -> max dzielnik = 65536)
	    const float MAX_16BIT_DIV = 65536.0f;

	    uint32_t psc_val = 0;
	    uint32_t arr_val = 0;

	    if (total_div <= MAX_16BIT_DIV)
	    {
	        // PRZYPADEK A: Dzielnik mieści się w samym ARR.
	        // Ustawiamy PSC = 0 dla MAKSYMALNEJ dokładności i rozdzielczości!
	        psc_val = 0;

	        float arr_raw = total_div - 1.0f;
	        if (arr_raw < 0.0f) arr_raw = 0.0f;

	        arr_val = (uint32_t)(arr_raw + 0.5f); // Zaokrąglenie do najbliższej całkowitej
	    }
	    else
	    {
	        // PRZYPADEK B: Niska częstotliwość – dzielnik przekracza 16 bitów.
	        // Liczymy MINIMALNY PSC, aby ARR był jak najwiekszy (dla dokładności).
	        float required_psc_mult = ceilf(total_div / MAX_16BIT_DIV);
	        psc_val = (uint32_t)required_psc_mult - 1;

	        if (psc_val > 65535)
	        {
	            psc_val = 65535; // Nasycenie górnego limitu PSC
	        }

	        // Wyliczamy optymalny ARR dla wyznaczonego PSC
	        float arr_raw = (total_div / (float)(psc_val + 1)) - 1.0f;
	        if (arr_raw < 0.0f) arr_raw = 0.0f;

	        arr_val = (uint32_t)(arr_raw + 0.5f);
	    }

	    if (arr_val > 65535)
	    {
	        arr_val = 65535;
	    }

	    *psc = psc_val;
	    *arr = arr_val;

}

void calc_arr_psc(uint32_t* psc, uint32_t* arr, float f)
{
	// 1. Obliczenie docelowej częstotliwości taktu timera
	    float target_timer_f = f;

	    // Zabezpieczenie przed wartościami nieprawidłowymi lub dzieleniem przez 0
	    if (target_timer_f <= 0.0f)
	    {
	        *psc = 0;
	        *arr = 65535;
	        return;
	    }

	    // 2. Wymagany całkowity dzielnik częstotliwości: (PSC + 1) * (ARR + 1)
	    float total_div = (float)TIM7_CLOCK_F / target_timer_f;

	    // Maksymalna wartość dla rejestru 16-bitowego (0..65535 -> max dzielnik = 65536)
	    const float MAX_16BIT_DIV = 65536.0f;

	    uint32_t psc_val = 0;
	    uint32_t arr_val = 0;

	    if (total_div <= MAX_16BIT_DIV)
	    {
	        // PRZYPADEK A: Dzielnik mieści się w samym ARR.
	        // Ustawiamy PSC = 0 dla MAKSYMALNEJ dokładności i rozdzielczości!
	        psc_val = 0;

	        float arr_raw = total_div - 1.0f;
	        if (arr_raw < 0.0f) arr_raw = 0.0f;

	        arr_val = (uint32_t)(arr_raw + 0.5f); // Zaokrąglenie do najbliższej całkowitej
	    }
	    else
	    {
	        // PRZYPADEK B: Niska częstotliwość – dzielnik przekracza 16 bitów.
	        // Liczymy MINIMALNY PSC, aby ARR był jak najwiekszy (dla dokładności).
	        float required_psc_mult = ceilf(total_div / MAX_16BIT_DIV);
	        psc_val = (uint32_t)required_psc_mult - 1;

	        if (psc_val > 65535)
	        {
	            psc_val = 65535; // Nasycenie górnego limitu PSC
	        }

	        // Wyliczamy optymalny ARR dla wyznaczonego PSC
	        float arr_raw = (total_div / (float)(psc_val + 1)) - 1.0f;
	        if (arr_raw < 0.0f) arr_raw = 0.0f;

	        arr_val = (uint32_t)(arr_raw + 0.5f);
	    }

	    if (arr_val > 65535)
	    {
	        arr_val = 65535;
	    }

	    *psc = psc_val;
	    *arr = arr_val;

}


static void update_base_timer(TIM_HandleTypeDef *htim, uint32_t psc, uint32_t arr)
{
    __HAL_TIM_SET_PRESCALER(htim, psc);
    __HAL_TIM_SET_AUTORELOAD(htim, arr);
    __HAL_TIM_SET_COUNTER(htim, 0U);
    htim->Instance->EGR = TIM_EGR_UG;
}

static void update_output_pwm_timer(TIM_HandleTypeDef *htim, const MeasurementConfig& config)
{
    uint32_t arr;
    uint32_t psc;

    calc_arr_psc(&psc, &arr, config);
    update_base_timer(htim, psc, arr);
    __HAL_TIM_SET_COMPARE(htim, TIM_CHANNEL_4, (arr + 1U) / 2U);

}

static void update_output_pwm_timer(TIM_HandleTypeDef *htim, uint32_t arr, uint32_t psc)
{

    update_base_timer(htim, psc, arr);
    __HAL_TIM_SET_COMPARE(htim, TIM_CHANNEL_4, (arr + 1U) / 2U);

}

static void config_opamp()
{
	GPIO_InitTypeDef GPIO_InitStruct = {0};
    HAL_TIM_PWM_Stop(&htim3, TIM_CHANNEL_4);
	HAL_OPAMP_Stop(&hopamp3);

	GPIO_InitStruct.Pin = GPIO_PIN_1;
	GPIO_InitStruct.Mode = GPIO_MODE_ANALOG;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

	hopamp3.Instance = OPAMP3;
	hopamp3.Init.PowerMode = OPAMP_POWERMODE_NORMALSPEED;
	hopamp3.Init.Mode = OPAMP_FOLLOWER_MODE;
	hopamp3.Init.NonInvertingInput = OPAMP_NONINVERTINGINPUT_DAC;
	hopamp3.Init.InternalOutput = DISABLE;
	hopamp3.Init.UserTrimming = OPAMP_TRIMMING_FACTORY;

	if (HAL_OPAMP_Init(&hopamp3) != HAL_OK)
	{
	Error_Handler();
	}

    HAL_OPAMP_Start(&hopamp3);
    current_excitation = MeasurementExcitation::SINE;
}

static void config_pwm()
{
	GPIO_InitTypeDef GPIO_InitStruct = {0};

	HAL_OPAMP_Stop(&hopamp3);

	HAL_DAC_Stop_DMA(&hdac3, DAC_CHANNEL_2);

	GPIO_InitStruct.Pin = GPIO_PIN_1;
	GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
	GPIO_InitStruct.Alternate = GPIO_AF2_TIM3;
	HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

	HAL_TIM_PWM_Start(&htim3, TIM_CHANNEL_4);
	current_excitation = MeasurementExcitation::PWM;
}


static OutputTiming calc_output_timing(const MeasurementConfig& cfg)
{
    OutputTiming t{};
    calc_arr_psc(&t.psc, &t.arr, cfg);

    const double mult = (cfg.excitation == MeasurementExcitation::PWM) ? 1.0 : SINE_LUT_LENGTH;
    t.f_actual = TIM7_CLOCK_F / ((t.psc + 1.0) * (t.arr + 1.0) * mult);

    if (gen_mixer_sync_on)
    	calc_hrtim_params(&t.hr_psc, &t.hr_period, &t.hr_rep, t.f_actual);
    else
    	calc_hrtim_params(&t.hr_psc, &t.hr_period, &t.hr_rep, cfg.freq_mixer);
    return t;
}


static uint32_t adc_mult_for(double f)
{
    uint32_t n = (uint32_t)std::ceil(ADC_FS_MIN / f);
    if (n < ADC_N_MIN) n = ADC_N_MIN;
    return n | 1U;
}

void setup_apply_config(const MeasurementConfig& config)
{
	output_prepare_sine_lut(config.amp_output);
	afe_apply_config(config.afe);

	auto o_tim = calc_output_timing(config);
	const uint32_t n_adc = adc_mult_for(o_tim.f_actual);
	uint32_t adc_psc, adc_arr;
	calc_arr_psc(&adc_psc, &adc_arr, n_adc * o_tim.f_actual);

	update_output_pwm_timer(&htim3, o_tim.arr, o_tim.psc);
	update_base_timer(&htim6, o_tim.psc, o_tim.arr);
	update_base_timer(&htim7, adc_psc, adc_arr);

	if (current_excitation != config.excitation)
	{
		switch (config.excitation)
		{
		case MeasurementExcitation::PWM:
			config_pwm();
			signal_output_start_pwm(&htim3);
			break;
		case MeasurementExcitation::SINE:
			config_opamp();
			signal_output_start_sine(&hdac3, &htim6);
			break;
		default:
			break;
		}

	}

	update_hrtim_timer_c_freq(&hhrtim1, o_tim.hr_psc, o_tim.hr_period, o_tim.hr_rep);
	resync_outputs();
}


void start_output()
{
	HAL_TIM_Base_Start(&htim6);
	HAL_HRTIM_WaveformOutputStart(&hhrtim1, HRTIM_OUTPUT_TC1 | HRTIM_OUTPUT_TC2);
	HAL_HRTIM_WaveformCountStart(&hhrtim1, HRTIM_TIMERID_TIMER_C);

}



