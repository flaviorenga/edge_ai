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
#include "adc.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <math.h>

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define USER_N_BUF          4096
#define USER_N_BLK          2048
#define USER_FS_HZ          200000
#define USER_CAL_BLOCKS     293
#define USER_WARM_BLOCKS    49
#define USER_REPORT_BLOCKS  98
#define USER_THR_FACTOR     2.0f

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

volatile uint16_t   USER_Buf[USER_N_BUF];

DMA_HandleTypeDef   USER_Hdma;
DMA_QListTypeDef    USER_Queue;
DMA_NodeTypeDef     USER_Node;
DMA_NodeConfTypeDef USER_NodeConf;

volatile uint32_t   USER_Count = 0;

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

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

  uint8_t  USER_Half;
  uint8_t  USER_Above  = 0;

  uint16_t USER_I;

  uint32_t USER_New;
  uint32_t USER_Done   = 0;
  uint32_t USER_Off;
  uint32_t USER_X;
  uint32_t USER_Sx;
  uint32_t USER_Evt    = 0;
  uint32_t USER_CalN   = 0;
  uint32_t USER_WinN   = 0;

  uint64_t USER_Sxx;
  uint64_t USER_Var;

  float    USER_Rms;
  float    USER_RmsPk  = 0.0f;
  float    USER_RmsSum = 0.0f;
  float    USER_RmsM;
  float    USER_CalPow = 0.0f;
  float    USER_Floor  = 0.0f;
  float    USER_Thr    = 0.0f;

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
  MX_USART2_UART_Init();
  MX_TIM6_Init();
  MX_ADC1_Init();
  /* USER CODE BEGIN 2 */

  __HAL_RCC_GPDMA1_CLK_ENABLE();

  USER_Hdma.Instance                         = GPDMA1_Channel0;
  USER_Hdma.InitLinkedList.Priority          = DMA_HIGH_PRIORITY;
  USER_Hdma.InitLinkedList.LinkStepMode      = DMA_LSM_FULL_EXECUTION;
  USER_Hdma.InitLinkedList.LinkAllocatedPort = DMA_LINK_ALLOCATED_PORT0;
  USER_Hdma.InitLinkedList.TransferEventMode = DMA_TCEM_BLOCK_TRANSFER;
  USER_Hdma.InitLinkedList.LinkedListMode    = DMA_LINKEDLIST_CIRCULAR;
  HAL_DMAEx_List_Init(&USER_Hdma);

  HAL_NVIC_SetPriority(GPDMA1_Channel0_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(GPDMA1_Channel0_IRQn);

  USER_NodeConf.NodeType                   = DMA_GPDMA_LINEAR_NODE;
  USER_NodeConf.Init.Request               = GPDMA1_REQUEST_ADC1;
  USER_NodeConf.Init.BlkHWRequest          = DMA_BREQ_SINGLE_BURST;
  USER_NodeConf.Init.Direction             = DMA_PERIPH_TO_MEMORY;
  USER_NodeConf.Init.SrcInc                = DMA_SINC_FIXED;
  USER_NodeConf.Init.DestInc               = DMA_DINC_INCREMENTED;
  USER_NodeConf.Init.SrcDataWidth          = DMA_SRC_DATAWIDTH_HALFWORD;
  USER_NodeConf.Init.DestDataWidth         = DMA_DEST_DATAWIDTH_HALFWORD;
  USER_NodeConf.Init.Priority              = DMA_HIGH_PRIORITY;
  USER_NodeConf.Init.SrcBurstLength        = 1;
  USER_NodeConf.Init.DestBurstLength       = 1;
  USER_NodeConf.Init.TransferAllocatedPort = DMA_SRC_ALLOCATED_PORT0
                                           | DMA_DEST_ALLOCATED_PORT1;
  USER_NodeConf.Init.TransferEventMode     = DMA_TCEM_BLOCK_TRANSFER;
  USER_NodeConf.Init.Mode                  = DMA_NORMAL;

  USER_NodeConf.TriggerConfig.TriggerPolarity =
    DMA_TRIG_POLARITY_MASKED;
  USER_NodeConf.DataHandlingConfig.DataExchange =
    DMA_EXCHANGE_NONE;
  USER_NodeConf.DataHandlingConfig.DataAlignment =
    DMA_DATA_RIGHTALIGN_ZEROPADDED;

  HAL_DMAEx_List_BuildNode(&USER_NodeConf, &USER_Node);
  HAL_DMAEx_List_InsertNode_Tail(&USER_Queue, &USER_Node);
  HAL_DMAEx_List_SetCircularMode(&USER_Queue);
  HAL_DMAEx_List_LinkQ(&USER_Hdma, &USER_Queue);
  __HAL_LINKDMA(&hadc1, DMA_Handle, USER_Hdma);

  HAL_ADCEx_Calibration_Start(&hadc1, ADC_CALIB_OFFSET, ADC_SINGLE_ENDED);
  HAL_ADC_Start_DMA(&hadc1, (uint32_t *)USER_Buf, USER_N_BUF);

  snprintf(USER_Buffer, sizeof(USER_Buffer),
           "\r\nFS %d Hz | BLOCK %d | BUFFER %d | BUDGET %lu cyc\r\n",
           USER_FS_HZ, USER_N_BLK, USER_N_BUF,
           (uint32_t)USER_N_BLK * (SystemCoreClock / USER_FS_HZ));
  HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                    strlen(USER_Buffer), HAL_MAX_DELAY);

  snprintf(USER_Buffer, sizeof(USER_Buffer),
           "CALIBRATION: keep quiet for 3 s...\r\n");
  HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                    strlen(USER_Buffer), HAL_MAX_DELAY);

  HAL_TIM_Base_Start(&htim6);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    if (USER_Count != USER_Done)
    {
      USER_New  = USER_Count;
      USER_Done = USER_New;
      USER_Half = ((USER_New % 2) == 1) ? 0 : 1;
      USER_Off  = USER_Half * USER_N_BLK;

      USER_Sx  = 0;
      USER_Sxx = 0;
      for (USER_I = 0; USER_I < USER_N_BLK; USER_I++)
      {
        USER_X    = USER_Buf[USER_Off + USER_I];
        USER_Sx  += USER_X;
        USER_Sxx += (uint64_t)USER_X * USER_X;
      }

      USER_Var  = (uint64_t)USER_N_BLK * USER_Sxx
                - (uint64_t)USER_Sx * USER_Sx;
      USER_Rms  = sqrtf((float)USER_Var) / USER_N_BLK;

      /* CALIBRATION */
      if (USER_CalN < USER_CAL_BLOCKS)
      {
        if (USER_CalN >= USER_WARM_BLOCKS)
        {
          USER_CalPow += USER_Rms * USER_Rms;
        }
        USER_CalN++;

        if (USER_CalN == USER_CAL_BLOCKS)
        {
          USER_Floor = sqrtf(USER_CalPow
                             / (USER_CAL_BLOCKS - USER_WARM_BLOCKS));
          USER_Thr   = USER_THR_FACTOR * USER_Floor;

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "FLOOR RMS %lu.%lu | THR RMS %lu.%lu\r\n\r\n",
                   (uint32_t)(USER_Floor * 10.0f) / 10,
                   (uint32_t)(USER_Floor * 10.0f) % 10,
                   (uint32_t)(USER_Thr * 10.0f) / 10,
                   (uint32_t)(USER_Thr * 10.0f) % 10);
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);
        }
      }
      /* DETECTION */
      else
      {
        if (USER_Rms > USER_Thr)
        {
          if (USER_Above == 0)
          {
            USER_Evt++;
          }
          USER_Above = 1;
          HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_SET);
        }
        else
        {
          USER_Above = 0;
          HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_RESET);
        }
        if (USER_Rms > USER_RmsPk)
        {
          USER_RmsPk = USER_Rms;
        }
        USER_RmsSum += USER_Rms * USER_Rms;
        USER_WinN++;

        /* REPORT */
        if (USER_WinN >= USER_REPORT_BLOCKS)
        {
          USER_RmsM = sqrtf(USER_RmsSum / USER_WinN);

          snprintf(USER_Buffer, sizeof(USER_Buffer),
                   "RMS-PK %lu.%lu | RMS-E %lu.%lu | events %lu\r\n",
                   (uint32_t)(USER_RmsPk * 10.0f) / 10,
                   (uint32_t)(USER_RmsPk * 10.0f) % 10,
                   (uint32_t)(USER_RmsM * 10.0f) / 10,
                   (uint32_t)(USER_RmsM * 10.0f) % 10, USER_Evt);
          HAL_UART_Transmit(&huart2, (uint8_t *)USER_Buffer,
                            strlen(USER_Buffer), HAL_MAX_DELAY);
          USER_RmsPk  = 0.0f;
          USER_RmsSum = 0.0f;
          USER_WinN   = 0;
          HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin);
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
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLMBOOST = RCC_PLLMBOOST_DIV1;
  RCC_OscInitStruct.PLL.PLLM = 1;
  RCC_OscInitStruct.PLL.PLLN = 8;
  RCC_OscInitStruct.PLL.PLLP = 2;
  RCC_OscInitStruct.PLL.PLLQ = 2;
  RCC_OscInitStruct.PLL.PLLR = 1;
  RCC_OscInitStruct.PLL.PLLRGE = RCC_PLLVCIRANGE_1;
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

void HAL_ADC_ConvHalfCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1)
  {
    USER_Count++;
  }
}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1)
  {
    USER_Count++;
  }
}

void GPDMA1_Channel0_IRQHandler(void)
{
  HAL_DMA_IRQHandler(&USER_Hdma);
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
