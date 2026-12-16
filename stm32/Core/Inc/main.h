/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32g4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

void HAL_HRTIM_MspPostInit(HRTIM_HandleTypeDef *hhrtim);

void HAL_TIM_MspPostInit(TIM_HandleTypeDef *htim);

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define C_VIN_Pin GPIO_PIN_2
#define C_VIN_GPIO_Port GPIOA
#define C_VGEN_Pin GPIO_PIN_3
#define C_VGEN_GPIO_Port GPIOA
#define C_GND_Pin GPIO_PIN_4
#define C_GND_GPIO_Port GPIOA
#define P2G1_Pin GPIO_PIN_5
#define P2G1_GPIO_Port GPIOA
#define P2G2_Pin GPIO_PIN_7
#define P2G2_GPIO_Port GPIOA
#define C_ATT_Pin GPIO_PIN_2
#define C_ATT_GPIO_Port GPIOB
#define P2G3_Pin GPIO_PIN_8
#define P2G3_GPIO_Port GPIOA
#define LED_READY_Pin GPIO_PIN_15
#define LED_READY_GPIO_Port GPIOA
#define LED_CALIBRATING_Pin GPIO_PIN_3
#define LED_CALIBRATING_GPIO_Port GPIOB
#define P1FB_Pin GPIO_PIN_4
#define P1FB_GPIO_Port GPIOB
#define P1G3_Pin GPIO_PIN_5
#define P1G3_GPIO_Port GPIOB
#define P1G1_Pin GPIO_PIN_6
#define P1G1_GPIO_Port GPIOB
#define P1G2_Pin GPIO_PIN_7
#define P1G2_GPIO_Port GPIOB
#define ACDC_Pin GPIO_PIN_9
#define ACDC_GPIO_Port GPIOB

/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
