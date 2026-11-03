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

#define DMA_BUFFER_SIZE       4096
#define BLOCK_SIZE            2048
#define FS_HZ                 200000
#define CALIBRATION_BLOCKS    293
#define WARMUP_BLOCKS         49
#define FRAME_BLOCKS          2
#define THRESHOLD_ON_FACTOR   2.0f
#define THRESHOLD_OFF_FACTOR  1.5f

#define TEST_DELAY_MS         0
#define ADC_MAX_SCALE         16383

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

volatile uint16_t   dma_buffer[DMA_BUFFER_SIZE];

DMA_HandleTypeDef   dma_channel;
DMA_QListTypeDef    dma_queue;
DMA_NodeTypeDef     dma_node;
DMA_NodeConfTypeDef dma_node_config;

volatile uint32_t   blocks_ready = 0;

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

  uint8_t  half_ready;
  uint8_t  in_event                   = 0;

  uint16_t n;

  uint32_t blocks_snapshot;
  uint32_t blocks_done                = 0;
  uint32_t half_start;
  uint32_t raw_code;
  uint32_t code_sum;
  uint32_t event_count                = 0;
  uint32_t calibration_block_count    = 0;
  uint32_t frame_block_count          = 0;

  uint32_t count_lost                 = 0;
  uint32_t count_late                 = 0;
  uint32_t frame_clip_count           = 0;

  uint64_t code_square_sum;
  uint64_t variance_n2;

  float    block_rms;
  float    frame_rms_peak             = 0.0f;
  float    frame_power_sum            = 0.0f;
  float    frame_rms_energy;
  float    calibration_power_sum      = 0.0f;
  float    noise_floor_rms            = 0.0f;
  float    threshold_on_rms           = 0.0f;
  float    threshold_off_rms          = 0.0f;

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
  MX_USART2_UART_Init();
  MX_TIM6_Init();
  MX_ADC1_Init();
  /* USER CODE BEGIN 2 */

  __HAL_RCC_GPDMA1_CLK_ENABLE();

  dma_channel.Instance                         = GPDMA1_Channel0;
  dma_channel.InitLinkedList.Priority          = DMA_HIGH_PRIORITY;
  dma_channel.InitLinkedList.LinkStepMode      = DMA_LSM_FULL_EXECUTION;
  dma_channel.InitLinkedList.LinkAllocatedPort = DMA_LINK_ALLOCATED_PORT0;
  dma_channel.InitLinkedList.TransferEventMode = DMA_TCEM_BLOCK_TRANSFER;
  dma_channel.InitLinkedList.LinkedListMode    = DMA_LINKEDLIST_CIRCULAR;
  HAL_DMAEx_List_Init(&dma_channel);

  HAL_NVIC_SetPriority(GPDMA1_Channel0_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(GPDMA1_Channel0_IRQn);

  dma_node_config.NodeType                   = DMA_GPDMA_LINEAR_NODE;
  dma_node_config.Init.Request               = GPDMA1_REQUEST_ADC1;
  dma_node_config.Init.BlkHWRequest          = DMA_BREQ_SINGLE_BURST;
  dma_node_config.Init.Direction             = DMA_PERIPH_TO_MEMORY;
  dma_node_config.Init.SrcInc                = DMA_SINC_FIXED;
  dma_node_config.Init.DestInc               = DMA_DINC_INCREMENTED;
  dma_node_config.Init.SrcDataWidth          = DMA_SRC_DATAWIDTH_HALFWORD;
  dma_node_config.Init.DestDataWidth         = DMA_DEST_DATAWIDTH_HALFWORD;
  dma_node_config.Init.Priority              = DMA_HIGH_PRIORITY;
  dma_node_config.Init.SrcBurstLength        = 1;
  dma_node_config.Init.DestBurstLength       = 1;
  dma_node_config.Init.TransferAllocatedPort = DMA_SRC_ALLOCATED_PORT0
                                             | DMA_DEST_ALLOCATED_PORT1;
  dma_node_config.Init.TransferEventMode     = DMA_TCEM_BLOCK_TRANSFER;
  dma_node_config.Init.Mode                  = DMA_NORMAL;

  dma_node_config.TriggerConfig.TriggerPolarity =
    DMA_TRIG_POLARITY_MASKED;
  dma_node_config.DataHandlingConfig.DataExchange =
    DMA_EXCHANGE_NONE;
  dma_node_config.DataHandlingConfig.DataAlignment =
    DMA_DATA_RIGHTALIGN_ZEROPADDED;

  HAL_DMAEx_List_BuildNode(&dma_node_config, &dma_node);
  HAL_DMAEx_List_InsertNode_Tail(&dma_queue, &dma_node);
  HAL_DMAEx_List_SetCircularMode(&dma_queue);
  HAL_DMAEx_List_LinkQ(&dma_channel, &dma_queue);
  __HAL_LINKDMA(&hadc1, DMA_Handle, dma_channel);

  HAL_ADCEx_Calibration_Start(&hadc1, ADC_CALIB_OFFSET, ADC_SINGLE_ENDED);
  HAL_ADC_Start_DMA(&hadc1, (uint32_t *)dma_buffer, DMA_BUFFER_SIZE);

  snprintf(uart_text, sizeof(uart_text),
           "\r\nFS %d Hz | BLOCK %d | BUFFER %d | BUDGET %lu cyc\r\n",
           FS_HZ, BLOCK_SIZE, DMA_BUFFER_SIZE,
           (uint32_t)BLOCK_SIZE
           * (SystemCoreClock / FS_HZ));
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  snprintf(uart_text, sizeof(uart_text),
           "CALIBRATION: keep quiet for 3 s...\r\n");
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_TIM_Base_Start(&htim6);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    if (blocks_ready != blocks_done)
    {
      blocks_snapshot = blocks_ready;
      if ((blocks_snapshot - blocks_done) > 1)
      {
        count_lost += blocks_snapshot - blocks_done - 1;
      }
      blocks_done = blocks_snapshot;
      half_ready  = ((blocks_snapshot % 2) == 1) ? 0 : 1;
      half_start  = half_ready * BLOCK_SIZE;

      if (TEST_DELAY_MS > 0)
      {
        HAL_Delay(TEST_DELAY_MS);
      }

      code_sum        = 0;
      code_square_sum = 0;
      for (n = 0; n < BLOCK_SIZE; n++)
      {
        raw_code         = dma_buffer[half_start + n];
        code_sum        += raw_code;
        code_square_sum += (uint64_t)raw_code * raw_code;
        if ((raw_code == 0) || (raw_code >= ADC_MAX_SCALE))
        {
          frame_clip_count++;
        }
      }

      if (blocks_ready != blocks_snapshot)
      {
        count_late++;
      }

      variance_n2 = (uint64_t)BLOCK_SIZE * code_square_sum
                  - (uint64_t)code_sum * code_sum;
      block_rms   = sqrtf((float)variance_n2) / BLOCK_SIZE;

      if (calibration_block_count < CALIBRATION_BLOCKS)
      {
        if (calibration_block_count >= WARMUP_BLOCKS)
        {
          calibration_power_sum += block_rms * block_rms;
        }
        calibration_block_count++;

        if (calibration_block_count == CALIBRATION_BLOCKS)
        {
          noise_floor_rms   = sqrtf(calibration_power_sum
                                    / (CALIBRATION_BLOCKS
                                       - WARMUP_BLOCKS));
          threshold_on_rms  = THRESHOLD_ON_FACTOR * noise_floor_rms;
          threshold_off_rms = THRESHOLD_OFF_FACTOR * noise_floor_rms;
          frame_clip_count  = 0;

          snprintf(uart_text, sizeof(uart_text),
                   "FLOOR RMS %lu.%02lu | THR RMS %lu.%02lu"
                   " | THR-LO %lu.%02lu\r\n\r\n",
                   (uint32_t)(noise_floor_rms * 100.0f + 0.5f) / 100,
                   (uint32_t)(noise_floor_rms * 100.0f + 0.5f) % 100,
                   (uint32_t)(threshold_on_rms * 100.0f + 0.5f) / 100,
                   (uint32_t)(threshold_on_rms * 100.0f + 0.5f) % 100,
                   (uint32_t)(threshold_off_rms * 100.0f + 0.5f) / 100,
                   (uint32_t)(threshold_off_rms * 100.0f + 0.5f) % 100);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
        }
      }
      else
      {
        if ((in_event == 0) && (block_rms > threshold_on_rms))
        {
          in_event = 1;
          event_count++;
          HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_SET);
        }
        else if ((in_event == 1) && (block_rms < threshold_off_rms))
        {
          in_event = 0;
          HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_RESET);
        }
        if (block_rms > frame_rms_peak)
        {
          frame_rms_peak = block_rms;
        }
        frame_power_sum += block_rms * block_rms;
        frame_block_count++;

        if (frame_block_count >= FRAME_BLOCKS)
        {
          frame_rms_energy = sqrtf(frame_power_sum / frame_block_count);

          snprintf(uart_text, sizeof(uart_text),
                   "RMS-PK %lu.%02lu | RMS-E %lu.%02lu | events %lu"
                   " | lost %lu | late %lu | clip %lu | blk %lu\r\n",
                   (uint32_t)(frame_rms_peak * 100.0f + 0.5f) / 100,
                   (uint32_t)(frame_rms_peak * 100.0f + 0.5f) % 100,
                   (uint32_t)(frame_rms_energy * 100.0f + 0.5f) / 100,
                   (uint32_t)(frame_rms_energy * 100.0f + 0.5f) % 100,
                   event_count, count_lost, count_late,
                   frame_clip_count, blocks_done);
          HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                            strlen(uart_text), HAL_MAX_DELAY);
          frame_rms_peak       = 0.0f;
          frame_power_sum      = 0.0f;
          frame_clip_count     = 0;
          frame_block_count    = 0;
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
    blocks_ready++;
  }
}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1)
  {
    blocks_ready++;
  }
}

void GPDMA1_Channel0_IRQHandler(void)
{
  HAL_DMA_IRQHandler(&dma_channel);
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
