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
#define USER_IIS2MDC_WHOAMI   0x4F
#define USER_IIS2MDC_CFG_A    0x60
#define USER_IIS2MDC_CFG_C    0x62
#define USER_IIS2MDC_OUTX_L   0x68

#define USER_MAG_G_PER_LSB    0.0015f

#define USER_FIFO_SIZE        8

#define USER_STATE_IDLE       0
#define USER_STATE_TRAIN      1
#define USER_STATE_PREDICT    2

#define USER_N_TRAIN          400
#define USER_EPOCHS           100
#define USER_LR               0.05f
#define USER_THR_MARGIN       2.0f
#define USER_SCALE            0.5f
#define USER_INFER_EVERY      20

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

uint8_t USER_Raw[6];

volatile int16_t USER_Fifo[USER_FIFO_SIZE][3];
volatile uint8_t USER_Head = 0;
volatile uint8_t USER_Tail = 0;

float USER_W1[2][3] = { {  0.5f, -0.3f,  0.2f },
                        { -0.4f,  0.1f,  0.6f } };
float USER_B1[2]    =   {  0.0f,  0.0f };

float USER_W2[3][2] = { {  0.3f, -0.2f },
                        { -0.1f,  0.4f },
                        {  0.2f,  0.1f } };
float USER_B2[3]    =   {  0.0f,  0.0f,  0.0f };

float USER_Train[USER_N_TRAIN][3];

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

float USER_NN_Error(float USER_In[3], float USER_Hid[2], float USER_Out[3]);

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

  uint8_t  USER_WhoAmI = 0;
  uint8_t  USER_CfgA   = 0x88;
  uint8_t  USER_CfgC   = 0x10;
  uint8_t  USER_Key    = 0;
  uint8_t  USER_State  = USER_STATE_IDLE;
  uint8_t  USER_Blink  = 0;
  uint8_t  USER_Label  = 0;
  uint8_t  USER_Count  = 0;
  uint8_t  USER_I;
  uint8_t  USER_J;
  uint8_t  USER_K;

  uint16_t USER_NTrain = 0;
  uint16_t USER_Ep;
  uint16_t USER_S;

  float    USER_X[3];
  float    USER_Xn[3];
  float    USER_Mean[3] = { 0.0f, 0.0f, 0.0f };
  float    USER_H[2];
  float    USER_Y[3];
  float    USER_Dy[3];
  float    USER_Dz;
  float    USER_Err     = 0.0f;
  float    USER_Max     = 0.0f;
  float    USER_Thr     = 0.0f;
  float    USER_Score   = 0.0f;
  float    USER_Sum[3]  = { 0.0f, 0.0f, 0.0f };

  char     USER_Buffer[128];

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

  snprintf(USER_Buffer, sizeof(USER_Buffer), "\r\nSYSCLK = %lu Hz\r\n",
           SystemCoreClock);
  HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                    strlen(USER_Buffer), HAL_MAX_DELAY);

  HAL_Delay(100);

  HAL_I2C_Mem_Read(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_WHOAMI,
                   I2C_MEMADD_SIZE_8BIT, &USER_WhoAmI, 1, 100);

  snprintf(USER_Buffer, sizeof(USER_Buffer),
           "\r\n\r\nIIS2MDC WHO_AM_I = 0x%02X (default 0x40)\r\n",
           USER_WhoAmI);
  HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                    strlen(USER_Buffer), HAL_MAX_DELAY);

  HAL_I2C_Mem_Write(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_CFG_A,
                    I2C_MEMADD_SIZE_8BIT, &USER_CfgA, 1, 100);
  HAL_I2C_Mem_Write(&hi2c2, USER_IIS2MDC_ADDR, USER_IIS2MDC_CFG_C,
                    I2C_MEMADD_SIZE_8BIT, &USER_CfgC, 1, 100);

  snprintf(USER_Buffer, sizeof(USER_Buffer),
           "IDLE: press 's' on the keyboard to start MACHINE LEARNING\r\n");
  HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                    strlen(USER_Buffer), HAL_MAX_DELAY);

  HAL_TIM_Base_Start_IT(&htim6);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    if (USER_Tail != USER_Head)
    {
      USER_X[0] = USER_Fifo[USER_Tail][0] * USER_MAG_G_PER_LSB;
      USER_X[1] = USER_Fifo[USER_Tail][1] * USER_MAG_G_PER_LSB;
      USER_X[2] = USER_Fifo[USER_Tail][2] * USER_MAG_G_PER_LSB;
      USER_Tail = (USER_Tail + 1) % USER_FIFO_SIZE;

      /* IDLE */
      if (USER_State == USER_STATE_IDLE)
      {
        USER_Blink++;
        if (USER_Blink >= 10)
        {
          USER_Blink = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }
      }

      /* TRAIN */
      else if (USER_State == USER_STATE_TRAIN)
      {
        USER_Blink++;
        if (USER_Blink >= 10)
        {
          USER_Blink = 0;
          HAL_GPIO_TogglePin(LED2_GPIO_Port, LED2_Pin);
        }

        USER_Train[USER_NTrain][0] = USER_X[0];
        USER_Train[USER_NTrain][1] = USER_X[1];
        USER_Train[USER_NTrain][2] = USER_X[2];
        USER_NTrain++;

        if ((USER_NTrain % (USER_N_TRAIN / 10)) == 0)
        {
          uint8_t USER_Pct     = (USER_NTrain * 100) / USER_N_TRAIN;
          uint8_t USER_Hash    = USER_Pct / 10;
          char    USER_Bar[11] = "          ";

          for (USER_I = 0; USER_I < USER_Hash; USER_I++)
          {
            USER_Bar[USER_I] = '#';
          }

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "\rDATA COLLECTION: [%s] %d%%", USER_Bar, USER_Pct);
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);
        }

        if (USER_NTrain == USER_N_TRAIN)
        {
          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "\r\nDATASET: %d samples\r\n\r\n", USER_NTrain);
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);

          for (USER_I = 0; USER_I < 3; USER_I++)
          {
            for (USER_S = 0; USER_S < USER_N_TRAIN; USER_S++)
            {
              USER_Mean[USER_I] += USER_Train[USER_S][USER_I];
            }
            USER_Mean[USER_I] = USER_Mean[USER_I] / USER_N_TRAIN;

            for (USER_S = 0; USER_S < USER_N_TRAIN; USER_S++)
            {
              USER_Train[USER_S][USER_I] =
                (USER_Train[USER_S][USER_I] - USER_Mean[USER_I]) / USER_SCALE;
            }
          }

          for (USER_Ep = 0; USER_Ep < USER_EPOCHS; USER_Ep++)
          {
            for (USER_S = 0; USER_S < USER_N_TRAIN; USER_S++)
            {
              USER_NN_Error(USER_Train[USER_S], USER_H, USER_Y);

              for (USER_K = 0; USER_K < 3; USER_K++)
              {
                USER_Dy[USER_K] =
                  2.0f * (USER_Y[USER_K] - USER_Train[USER_S][USER_K]);
              }

              for (USER_J = 0; USER_J < 2; USER_J++)
              {
                USER_Dz = (USER_Dy[0] * USER_W2[0][USER_J]
                         + USER_Dy[1] * USER_W2[1][USER_J]
                         + USER_Dy[2] * USER_W2[2][USER_J])
                         * (1.0f - USER_H[USER_J] * USER_H[USER_J]);

                for (USER_I = 0; USER_I < 3; USER_I++)
                {
                  USER_W1[USER_J][USER_I] -=
                    USER_LR * USER_Dz * USER_Train[USER_S][USER_I];
                }
                USER_B1[USER_J] -= USER_LR * USER_Dz;
              }

              for (USER_K = 0; USER_K < 3; USER_K++)
              {
                for (USER_J = 0; USER_J < 2; USER_J++)
                {
                  USER_W2[USER_K][USER_J] -=
                    USER_LR * USER_Dy[USER_K] * USER_H[USER_J];
                }
                USER_B2[USER_K] -= USER_LR * USER_Dy[USER_K];
              }
            }

            if (((USER_Ep + 1) % (USER_EPOCHS / 10)) == 0)
            {
              uint8_t USER_Pct     = ((USER_Ep + 1) * 100) / USER_EPOCHS;
              uint8_t USER_Hash    = USER_Pct / 10;
              char    USER_Bar[11] = "          ";

              for (USER_I = 0; USER_I < USER_Hash; USER_I++)
              {
                USER_Bar[USER_I] = '#';
              }

              snprintf(USER_Buffer, sizeof(USER_Buffer),
                       "\rMODEL TRAINING: [%s] %d%%", USER_Bar, USER_Pct);
              HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                                strlen(USER_Buffer), HAL_MAX_DELAY);
            }
          }

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "\r\n\r\nMODEL INFERENCE:\r\n\r\n");
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);

          USER_Max = 0.0f;
          for (USER_S = 0; USER_S < USER_N_TRAIN; USER_S++)
          {
            USER_Err = USER_NN_Error(USER_Train[USER_S], USER_H, USER_Y);
            if (USER_Err > USER_Max)
            {
              USER_Max = USER_Err;
            }
          }
          USER_Thr = USER_THR_MARGIN * USER_Max;

          USER_State = USER_STATE_PREDICT;
        }
      }

      /* PREDICT */
      else
      {
        for (USER_I = 0; USER_I < 3; USER_I++)
        {
          USER_Sum[USER_I] += USER_X[USER_I];
        }
        USER_Count++;

        if (USER_Count >= USER_INFER_EVERY)
        {
          for (USER_I = 0; USER_I < 3; USER_I++)
          {
            USER_X[USER_I]   = USER_Sum[USER_I] / USER_INFER_EVERY;
            USER_Sum[USER_I] = 0.0f;
          }
          USER_Count = 0;

          for (USER_I = 0; USER_I < 3; USER_I++)
          {
            USER_Xn[USER_I] = (USER_X[USER_I] - USER_Mean[USER_I]) / USER_SCALE;
          }

          USER_Err   = USER_NN_Error(USER_Xn, USER_H, USER_Y);
          USER_Score = 100.0f * USER_Err / USER_Thr;
          if (USER_Score > 999.0f)
          {
            USER_Score = 999.0f;
          }

          if (USER_Err < USER_Thr)
          {
            USER_Label = 1;
            HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_SET);
            HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_RESET);
          }
          else
          {
            USER_Label = 0;
            HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_RESET);
            HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_SET);
          }

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "x %6d y %6d z %6d mG | score %4d | %d          \r\n",
                   (int)(USER_X[0] * 1000.0f), (int)(USER_X[1] * 1000.0f),
                   (int)(USER_X[2] * 1000.0f), (int)USER_Score, USER_Label);
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);
        }
      }
    }

    if (USER_State == USER_STATE_IDLE)
    {
      if (HAL_UART_Receive(&huart2, &USER_Key, 1, 0) == HAL_OK)
      {
        if (USER_Key == 's')
        {
          USER_State = USER_STATE_TRAIN;
          HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_SET);

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "\r\nDATA COLLECTION: [          ] 0%%");
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);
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
                        I2C_MEMADD_SIZE_8BIT, USER_Raw, 6);
  }
}

void HAL_I2C_MemRxCpltCallback(I2C_HandleTypeDef *hi2c)
{
  if (hi2c->Instance == I2C2)
  {
    uint8_t USER_Next = (USER_Head + 1) % USER_FIFO_SIZE;

    if (USER_Next != USER_Tail)
    {
      USER_Fifo[USER_Head][0] = (int16_t)((USER_Raw[1] << 8) | USER_Raw[0]);
      USER_Fifo[USER_Head][1] = (int16_t)((USER_Raw[3] << 8) | USER_Raw[2]);
      USER_Fifo[USER_Head][2] = (int16_t)((USER_Raw[5] << 8) | USER_Raw[4]);
      USER_Head = USER_Next;
    }
  }
}

float USER_NN_Error(float USER_In[3], float USER_Hid[2], float USER_Out[3])
{
  uint8_t USER_J;
  uint8_t USER_K;
  float   USER_E = 0.0f;

  for (USER_J = 0; USER_J < 2; USER_J++)
  {
    USER_Hid[USER_J] = tanhf(USER_W1[USER_J][0] * USER_In[0]
                           + USER_W1[USER_J][1] * USER_In[1]
                           + USER_W1[USER_J][2] * USER_In[2]
                           + USER_B1[USER_J]);
  }

  for (USER_K = 0; USER_K < 3; USER_K++)
  {
    USER_Out[USER_K] = USER_W2[USER_K][0] * USER_Hid[0]
                     + USER_W2[USER_K][1] * USER_Hid[1]
                     + USER_B2[USER_K];

    USER_E += (USER_Out[USER_K] - USER_In[USER_K])
            * (USER_Out[USER_K] - USER_In[USER_K]);
  }

  return USER_E;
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
