/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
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
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "i2c.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

#include <stdio.h>
#include <string.h>
#include <math.h>

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define IIS2MDC_ADDRESS       (0x1E << 1)
#define IIS2MDC_WHO_AM_I      0x4F
#define IIS2MDC_CFG_A         0x60
#define IIS2MDC_CFG_C         0x62
#define IIS2MDC_OUTX_L        0x68

#define FIELD_GAUSS_PER_LSB   0.0015f

#define FIFO_SIZE             8

#define STATE_IDLE            0
#define STATE_TRAIN           1
#define STATE_PREDICT         2

#define TRAIN_SAMPLES         400
#define EPOCHS                100
#define LEARNING_RATE         0.05f
#define THRESHOLD_FACTOR      2.0f
#define INPUT_SCALE           0.5f
#define INFERENCE_SAMPLES     20

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

uint8_t          raw_bytes[6];

volatile int16_t field_fifo[FIFO_SIZE][3];
volatile uint8_t fifo_head = 0;
volatile uint8_t fifo_tail = 0;

float            w1[2][3] = { {  0.5f, -0.3f,  0.2f },
                              { -0.4f,  0.1f,  0.6f } };
float            b1[2]    =   {  0.0f,  0.0f };

float            w2[3][2] = { {  0.3f, -0.2f },
                              { -0.1f,  0.4f },
                              {  0.2f,  0.1f } };
float            b2[3]    =   {  0.0f,  0.0f,  0.0f };

float            train_data[TRAIN_SAMPLES][3];

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

float network_error(float x_in[3], float hidden[2], float x_out[3]);

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  uint8_t  who_am_i           = 0;
  uint8_t  config_a_value     = 0x88;
  uint8_t  config_c_value     = 0x10;
  uint8_t  key                = 0;
  uint8_t  state              = STATE_IDLE;
  uint8_t  blink_count        = 0;
  uint8_t  label              = 0;
  uint8_t  inference_count    = 0;
  uint8_t  i;
  uint8_t  j;
  uint8_t  k;

  uint16_t train_count        = 0;
  uint16_t epoch;
  uint16_t n;

  float    field_gauss[3];
  float    field_normalized[3];
  float    train_mean[3]      = { 0.0f, 0.0f, 0.0f };
  float    hidden[2];
  float    reconstruction[3];
  float    gradient_output[3];
  float    gradient_hidden;
  float    error              = 0.0f;
  float    error_max          = 0.0f;
  float    threshold          = 0.0f;
  float    score              = 0.0f;
  float    field_sum[3]       = { 0.0f, 0.0f, 0.0f };

  char     uart_text[128];

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_I2C2_Init();
  MX_USART2_UART_Init();
  MX_TIM6_Init();
  /* USER CODE BEGIN 2 */

  snprintf(uart_text, sizeof(uart_text), "\r\nSYSCLK = %lu Hz\r\n",
           SystemCoreClock);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_Delay(100);

  HAL_I2C_Mem_Read(&hi2c2, IIS2MDC_ADDRESS, IIS2MDC_WHO_AM_I,
                   I2C_MEMADD_SIZE_8BIT, &who_am_i, 1, 100);

  snprintf(uart_text, sizeof(uart_text),
           "\r\n\r\nIIS2MDC WHO_AM_I = 0x%02X (default 0x40)\r\n",
           who_am_i);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_I2C_Mem_Write(&hi2c2, IIS2MDC_ADDRESS, IIS2MDC_CFG_A,
                    I2C_MEMADD_SIZE_8BIT, &config_a_value, 1, 100);
  HAL_I2C_Mem_Write(&hi2c2, IIS2MDC_ADDRESS, IIS2MDC_CFG_C,
                    I2C_MEMADD_SIZE_8BIT, &config_c_value, 1, 100);

  snprintf(uart_text, sizeof(uart_text),
           "IDLE: press 's' on the keyboard to start MACHINE LEARNING\r\n");
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_TIM_Base_Start_IT(&htim6);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    if (fifo_tail != fifo_head)
    {
      field_gauss[0] = field_fifo[fifo_tail][0] * FIELD_GAUSS_PER_LSB;
      field_gauss[1] = field_fifo[fifo_tail][1] * FIELD_GAUSS_PER_LSB;
      field_gauss[2] = field_fifo[fifo_tail][2] * FIELD_GAUSS_PER_LSB;
      fifo_tail      = (fifo_tail + 1) % FIFO_SIZE;

      /* IDLE */
      if (state == STATE_IDLE)
      {
        blink_count++;
        if (blink_count >= 10)
        {
          blink_count = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }
      }

      /* TRAIN */
      else if (state == STATE_TRAIN)
      {
        blink_count++;
        if (blink_count >= 10)
        {
          blink_count = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }

        train_data[train_count][0] = field_gauss[0];
        train_data[train_count][1] = field_gauss[1];
        train_data[train_count][2] = field_gauss[2];
        train_count++;

        if ((train_count % (TRAIN_SAMPLES / 10)) == 0)
        {
          uint8_t percent    = (train_count * 100) / TRAIN_SAMPLES;
          uint8_t hash_count = percent / 10;
          char    bar[11]    = "          ";

          for (i = 0; i < hash_count; i++)
          {
            bar[i] = '#';
          }

          snprintf(uart_text, sizeof(uart_text),
                   "\rDATA COLLECTION: [%s] %d%%", bar, percent);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }

        if (train_count == TRAIN_SAMPLES)
        {
          snprintf(uart_text, sizeof(uart_text),
                   "\r\nDATASET: %d samples\r\n\r\n", train_count);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);

          for (i = 0; i < 3; i++)
          {
            for (n = 0; n < TRAIN_SAMPLES; n++)
            {
              train_mean[i] += train_data[n][i];
            }
            train_mean[i] = train_mean[i] / TRAIN_SAMPLES;

            for (n = 0; n < TRAIN_SAMPLES; n++)
            {
              train_data[n][i] =
                (train_data[n][i] - train_mean[i]) / INPUT_SCALE;
            }
          }

          for (epoch = 0; epoch < EPOCHS; epoch++)
          {
            for (n = 0; n < TRAIN_SAMPLES; n++)
            {
              network_error(train_data[n], hidden, reconstruction);

              for (k = 0; k < 3; k++)
              {
                gradient_output[k] =
                  2.0f * (reconstruction[k] - train_data[n][k]);
              }

              for (j = 0; j < 2; j++)
              {
                gradient_hidden = (gradient_output[0] * w2[0][j]
                                 + gradient_output[1] * w2[1][j]
                                 + gradient_output[2] * w2[2][j])
                                 * (1.0f - hidden[j] * hidden[j]);

                for (i = 0; i < 3; i++)
                {
                  w1[j][i] -=
                    LEARNING_RATE * gradient_hidden * train_data[n][i];
                }
                b1[j] -= LEARNING_RATE * gradient_hidden;
              }

              for (k = 0; k < 3; k++)
              {
                for (j = 0; j < 2; j++)
                {
                  w2[k][j] -=
                    LEARNING_RATE * gradient_output[k] * hidden[j];
                }
                b2[k] -= LEARNING_RATE * gradient_output[k];
              }
            }

            if (((epoch + 1) % (EPOCHS / 10)) == 0)
            {
              uint8_t percent    = ((epoch + 1) * 100) / EPOCHS;
              uint8_t hash_count = percent / 10;
              char    bar[11]    = "          ";

              for (i = 0; i < hash_count; i++)
              {
                bar[i] = '#';
              }

              snprintf(uart_text, sizeof(uart_text),
                       "\rMODEL TRAINING: [%s] %d%%", bar, percent);
              HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                                strlen(uart_text), HAL_MAX_DELAY);
            }
          }

          snprintf(uart_text, sizeof(uart_text),
                   "\r\n\r\nMODEL INFERENCE:\r\n\r\n");
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);

          error_max = 0.0f;
          for (n = 0; n < TRAIN_SAMPLES; n++)
          {
            error = network_error(train_data[n], hidden, reconstruction);
            if (error > error_max)
            {
              error_max = error;
            }
          }
          threshold = THRESHOLD_FACTOR * error_max;

          state = STATE_PREDICT;
        }
      }

      /* PREDICT */
      else
      {
        for (i = 0; i < 3; i++)
        {
          field_sum[i] += field_gauss[i];
        }
        inference_count++;

        if (inference_count >= INFERENCE_SAMPLES)
        {
          for (i = 0; i < 3; i++)
          {
            field_gauss[i] = field_sum[i] / INFERENCE_SAMPLES;
            field_sum[i]   = 0.0f;
          }
          inference_count = 0;

          for (i = 0; i < 3; i++)
          {
            field_normalized[i] =
              (field_gauss[i] - train_mean[i]) / INPUT_SCALE;
          }

          error = network_error(field_normalized, hidden, reconstruction);
          score = 100.0f * error / threshold;
          if (score > 999.0f)
          {
            score = 999.0f;
          }

          if (error < threshold)
          {
            label = 1;
            HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_SET);
            HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_RESET);
          }
          else
          {
            label = 0;
            HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_RESET);
            HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_SET);
          }

          snprintf(uart_text, sizeof(uart_text),
                   "x %6d y %6d z %6d mG | score %4d | %d          \r\n",
                   (int)(field_gauss[0] * 1000.0f),
                   (int)(field_gauss[1] * 1000.0f),
                   (int)(field_gauss[2] * 1000.0f), (int)score, label);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }
      }
    }

    if (state == STATE_IDLE)
    {
      if (HAL_UART_Receive(&huart2, &key, 1, 0) == HAL_OK)
      {
        if (key == 's')
        {
          state = STATE_TRAIN;
          HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_SET);

          snprintf(uart_text, sizeof(uart_text),
                   "\r\nDATA COLLECTION: [          ] 0%%");
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }
      }
    }
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  if (HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_MSI;
  RCC_OscInitStruct.MSIState = RCC_MSI_ON;
  RCC_OscInitStruct.MSICalibrationValue = RCC_MSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.MSIClockRange = RCC_MSIRANGE_4;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_MSI;
  RCC_OscInitStruct.PLL.PLLMBOOST = RCC_PLLMBOOST_DIV1;
  RCC_OscInitStruct.PLL.PLLM = 1;
  RCC_OscInitStruct.PLL.PLLN = 32;
  RCC_OscInitStruct.PLL.PLLP = 2;
  RCC_OscInitStruct.PLL.PLLQ = 2;
  RCC_OscInitStruct.PLL.PLLR = 1;
  RCC_OscInitStruct.PLL.PLLRGE = RCC_PLLVCIRANGE_0;
  RCC_OscInitStruct.PLL.PLLFRACN = 0;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2
                              |RCC_CLOCKTYPE_PCLK3;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV1;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;
  RCC_ClkInitStruct.APB3CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_3) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
  if (htim->Instance == TIM6)
  {
    HAL_I2C_Mem_Read_IT(&hi2c2, IIS2MDC_ADDRESS, IIS2MDC_OUTX_L,
                        I2C_MEMADD_SIZE_8BIT, raw_bytes, 6);
  }
}

void HAL_I2C_MemRxCpltCallback(I2C_HandleTypeDef *hi2c)
{
  if (hi2c->Instance == I2C2)
  {
    uint8_t fifo_next = (fifo_head + 1) % FIFO_SIZE;

    if (fifo_next != fifo_tail)
    {
      field_fifo[fifo_head][0] = (int16_t)((raw_bytes[1] << 8) | raw_bytes[0]);
      field_fifo[fifo_head][1] = (int16_t)((raw_bytes[3] << 8) | raw_bytes[2]);
      field_fifo[fifo_head][2] = (int16_t)((raw_bytes[5] << 8) | raw_bytes[4]);
      fifo_head                = fifo_next;
    }
  }
}

float network_error(float x_in[3], float hidden[2], float x_out[3])
{
  uint8_t j;
  uint8_t k;
  float   error = 0.0f;

  for (j = 0; j < 2; j++)
  {
    hidden[j] = tanhf(w1[j][0] * x_in[0]
                    + w1[j][1] * x_in[1]
                    + w1[j][2] * x_in[2]
                    + b1[j]);
  }

  for (k = 0; k < 3; k++)
  {
    x_out[k] = w2[k][0] * hidden[0]
             + w2[k][1] * hidden[1]
             + b2[k];

    error += (x_out[k] - x_in[k])
           * (x_out[k] - x_in[k]);
  }

  return error;
}

/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @param None
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
