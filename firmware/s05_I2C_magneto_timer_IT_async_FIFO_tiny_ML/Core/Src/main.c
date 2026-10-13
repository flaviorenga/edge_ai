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

#define USER_IIS2MDC_ADDR     (0x1E << 1)
#define USER_IIS2MDC_WHO_AM_I 0x4F
#define USER_IIS2MDC_CFG_A    0x60
#define USER_IIS2MDC_CFG_C    0x62
#define USER_IIS2MDC_OUTX_L   0x68

#define USER_MAG_G_PER_LSB    0.0015f

#define USER_FIFO_SIZE        8

#define USER_STATE_IDLE       0
#define USER_STATE_TRAIN      1
#define USER_STATE_PREDICT    2

#define USER_TRAIN_SAMPLES    400
#define USER_EPOCHS           100
#define USER_LR               0.05f
#define USER_THR_FACTOR       2.0f
#define USER_INPUT_SCALE      0.5f
#define USER_INFER_SAMPLES    20

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

uint8_t          raw_bytes[6];

volatile int16_t mag_fifo[USER_FIFO_SIZE][3];
volatile uint8_t fifo_head = 0;
volatile uint8_t fifo_tail = 0;

float            w1[2][3] = { {  0.5f, -0.3f,  0.2f },
                              { -0.4f,  0.1f,  0.6f } };
float            b1[2]    =   {  0.0f,  0.0f };

float            w2[3][2] = { {  0.3f, -0.2f },
                              { -0.1f,  0.4f },
                              {  0.2f,  0.1f } };
float            b2[3]    =   {  0.0f,  0.0f,  0.0f };

float            train_data[USER_TRAIN_SAMPLES][3];

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

float nn_error(float x_in[3], float hidden[2], float x_out[3]);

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

  uint8_t  who_am_i       = 0;
  uint8_t  config_a_value = 0x88;
  uint8_t  config_c_value = 0x10;
  uint8_t  key            = 0;
  uint8_t  state          = USER_STATE_IDLE;
  uint8_t  blink_count    = 0;
  uint8_t  label          = 0;
  uint8_t  infer_count    = 0;
  uint8_t  i;
  uint8_t  j;
  uint8_t  k;

  uint16_t train_count    = 0;
  uint16_t epoch;
  uint16_t s;

  float    mag_x[3];
  float    mag_norm[3];
  float    train_mean[3]  = { 0.0f, 0.0f, 0.0f };
  float    hidden[2];
  float    recon[3];
  float    grad_out[3];
  float    grad_hidden;
  float    err            = 0.0f;
  float    err_max        = 0.0f;
  float    thr            = 0.0f;
  float    score          = 0.0f;
  float    mag_sum[3]     = { 0.0f, 0.0f, 0.0f };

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

  HAL_I2C_Mem_Read(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_WHO_AM_I,
                   I2C_MEMADD_SIZE_8BIT, &who_am_i, 1, 100);

  snprintf(uart_text, sizeof(uart_text),
           "\r\n\r\nIIS2MDC WHO_AM_I = 0x%02X (default 0x40)\r\n",
           who_am_i);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_I2C_Mem_Write(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_CFG_A,
                    I2C_MEMADD_SIZE_8BIT, &config_a_value, 1, 100);
  HAL_I2C_Mem_Write(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_CFG_C,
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
      mag_x[0]  = mag_fifo[fifo_tail][0] * USER_MAG_G_PER_LSB;
      mag_x[1]  = mag_fifo[fifo_tail][1] * USER_MAG_G_PER_LSB;
      mag_x[2]  = mag_fifo[fifo_tail][2] * USER_MAG_G_PER_LSB;
      fifo_tail = (fifo_tail + 1) % USER_FIFO_SIZE;

      /* IDLE */
      if (state == USER_STATE_IDLE)
      {
        blink_count++;
        if (blink_count >= 10)
        {
          blink_count = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }
      }

      /* TRAIN */
      else if (state == USER_STATE_TRAIN)
      {
        blink_count++;
        if (blink_count >= 10)
        {
          blink_count = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }

        train_data[train_count][0] = mag_x[0];
        train_data[train_count][1] = mag_x[1];
        train_data[train_count][2] = mag_x[2];
        train_count++;

        if ((train_count % (USER_TRAIN_SAMPLES / 10)) == 0)
        {
          uint8_t pct     = (train_count * 100) / USER_TRAIN_SAMPLES;
          uint8_t n_hash  = pct / 10;
          char    bar[11] = "          ";

          for (i = 0; i < n_hash; i++)
          {
            bar[i] = '#';
          }

          snprintf(uart_text, sizeof(uart_text),
                   "\rDATA COLLECTION: [%s] %d%%", bar, pct);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }

        if (train_count == USER_TRAIN_SAMPLES)
        {
          snprintf(uart_text, sizeof(uart_text),
                   "\r\nDATASET: %d samples\r\n\r\n", train_count);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);

          for (i = 0; i < 3; i++)
          {
            for (s = 0; s < USER_TRAIN_SAMPLES; s++)
            {
              train_mean[i] += train_data[s][i];
            }
            train_mean[i] = train_mean[i] / USER_TRAIN_SAMPLES;

            for (s = 0; s < USER_TRAIN_SAMPLES; s++)
            {
              train_data[s][i] =
                (train_data[s][i] - train_mean[i]) / USER_INPUT_SCALE;
            }
          }

          for (epoch = 0; epoch < USER_EPOCHS; epoch++)
          {
            for (s = 0; s < USER_TRAIN_SAMPLES; s++)
            {
              nn_error(train_data[s], hidden, recon);

              for (k = 0; k < 3; k++)
              {
                grad_out[k] =
                  2.0f * (recon[k] - train_data[s][k]);
              }

              for (j = 0; j < 2; j++)
              {
                grad_hidden = (grad_out[0] * w2[0][j]
                             + grad_out[1] * w2[1][j]
                             + grad_out[2] * w2[2][j])
                             * (1.0f - hidden[j] * hidden[j]);

                for (i = 0; i < 3; i++)
                {
                  w1[j][i] -=
                    USER_LR * grad_hidden * train_data[s][i];
                }
                b1[j] -= USER_LR * grad_hidden;
              }

              for (k = 0; k < 3; k++)
              {
                for (j = 0; j < 2; j++)
                {
                  w2[k][j] -=
                    USER_LR * grad_out[k] * hidden[j];
                }
                b2[k] -= USER_LR * grad_out[k];
              }
            }

            if (((epoch + 1) % (USER_EPOCHS / 10)) == 0)
            {
              uint8_t pct     = ((epoch + 1) * 100) / USER_EPOCHS;
              uint8_t n_hash  = pct / 10;
              char    bar[11] = "          ";

              for (i = 0; i < n_hash; i++)
              {
                bar[i] = '#';
              }

              snprintf(uart_text, sizeof(uart_text),
                       "\rMODEL TRAINING: [%s] %d%%", bar, pct);
              HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                                strlen(uart_text), HAL_MAX_DELAY);
            }
          }

          snprintf(uart_text, sizeof(uart_text),
                   "\r\n\r\nMODEL INFERENCE:\r\n\r\n");
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);

          err_max = 0.0f;
          for (s = 0; s < USER_TRAIN_SAMPLES; s++)
          {
            err = nn_error(train_data[s], hidden, recon);
            if (err > err_max)
            {
              err_max = err;
            }
          }
          thr = USER_THR_FACTOR * err_max;

          state = USER_STATE_PREDICT;
        }
      }

      /* PREDICT */
      else
      {
        for (i = 0; i < 3; i++)
        {
          mag_sum[i] += mag_x[i];
        }
        infer_count++;

        if (infer_count >= USER_INFER_SAMPLES)
        {
          for (i = 0; i < 3; i++)
          {
            mag_x[i]   = mag_sum[i] / USER_INFER_SAMPLES;
            mag_sum[i] = 0.0f;
          }
          infer_count = 0;

          for (i = 0; i < 3; i++)
          {
            mag_norm[i] = (mag_x[i] - train_mean[i]) / USER_INPUT_SCALE;
          }

          err   = nn_error(mag_norm, hidden, recon);
          score = 100.0f * err / thr;
          if (score > 999.0f)
          {
            score = 999.0f;
          }

          if (err < thr)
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
                   (int)(mag_x[0] * 1000.0f), (int)(mag_x[1] * 1000.0f),
                   (int)(mag_x[2] * 1000.0f), (int)score, label);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }
      }
    }

    if (state == USER_STATE_IDLE)
    {
      if (HAL_UART_Receive(&huart2, &key, 1, 0) == HAL_OK)
      {
        if (key == 's')
        {
          state = USER_STATE_TRAIN;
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
    HAL_I2C_Mem_Read_IT(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_OUTX_L,
                        I2C_MEMADD_SIZE_8BIT, raw_bytes, 6);
  }
}

void HAL_I2C_MemRxCpltCallback(I2C_HandleTypeDef *hi2c)
{
  if (hi2c->Instance == I2C2)
  {
    uint8_t fifo_next = (fifo_head + 1) % USER_FIFO_SIZE;

    if (fifo_next != fifo_tail)
    {
      mag_fifo[fifo_head][0] = (int16_t)((raw_bytes[1] << 8) | raw_bytes[0]);
      mag_fifo[fifo_head][1] = (int16_t)((raw_bytes[3] << 8) | raw_bytes[2]);
      mag_fifo[fifo_head][2] = (int16_t)((raw_bytes[5] << 8) | raw_bytes[4]);
      fifo_head              = fifo_next;
    }
  }
}

float nn_error(float x_in[3], float hidden[2], float x_out[3])
{
  uint8_t j;
  uint8_t k;
  float   err = 0.0f;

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

    err += (x_out[k] - x_in[k])
         * (x_out[k] - x_in[k]);
  }

  return err;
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
