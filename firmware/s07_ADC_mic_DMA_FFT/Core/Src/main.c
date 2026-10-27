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
#include <math.h>
#include "arm_math.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define FS_HZ                 200000
#define BLOCK_SIZE            2048
#define FRAME_BLOCKS          4
#define DMA_BUFFER_SIZE       (2 * BLOCK_SIZE)
#define ADC_MAX_SCALE         16383
#define HANN_MEAN_SQUARE      0.375f

#define LOW_EDGE_HZ           4000
#define MID_EDGE_HZ           20000
#define ULTRA_EDGE_HZ         80000
#define LOW_LAST_BIN          ((LOW_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)
#define MID_LAST_BIN          ((MID_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)
#define ULTRA_LAST_BIN        ((ULTRA_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

volatile uint16_t          dma_buffer[DMA_BUFFER_SIZE];

float                      fourier_input[BLOCK_SIZE];
float                      fourier_output[BLOCK_SIZE];
float                      hann_window[BLOCK_SIZE];
arm_rfft_fast_instance_f32 fourier_instance;

DMA_HandleTypeDef          dma_channel;
DMA_QListTypeDef           dma_queue;
DMA_NodeTypeDef            dma_node;
DMA_NodeConfTypeDef        dma_node_config;

volatile uint32_t          blocks_ready = 0;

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
  uint8_t  fourier_status;

  uint16_t n;
  uint16_t k;

  uint32_t blocks_snapshot;
  uint32_t blocks_done          = 0;
  uint32_t half_start;
  uint32_t raw_code;
  uint32_t code_sum;
  uint32_t frame_block_count    = 0;

  uint32_t count_lost           = 0;
  uint32_t count_late           = 0;
  uint32_t frame_clip_count     = 0;

  uint32_t cycle_start;
  uint32_t cycle_block;
  uint32_t cycle_max            = 0;

  float    block_mean;
  float    center_code;
  float    bin_power;
  float    rms_scale;
  float    frame_energy_time    = 0.0f;
  float    frame_power_low      = 0.0f;
  float    frame_power_mid      = 0.0f;
  float    frame_power_ultra    = 0.0f;
  float    rms_time;
  float    rms_low;
  float    rms_mid;
  float    rms_ultra;

  char     uart_text[160];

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

  for (n = 0; n < BLOCK_SIZE; n++)
  {
    hann_window[n] = 0.5f - 0.5f * cosf(2.0f * PI * n / BLOCK_SIZE);
  }
  fourier_status = (uint8_t)arm_rfft_fast_init_f32(&fourier_instance,
                                                   BLOCK_SIZE);
  rms_scale      = 2.0f / ((float)BLOCK_SIZE * BLOCK_SIZE
                           * HANN_MEAN_SQUARE);

#if defined(DCB)
  DCB->DEMCR |= DCB_DEMCR_TRCENA_Msk;
#else
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
#endif
  DWT->CYCCNT  = 0;
  DWT->CTRL   |= DWT_CTRL_CYCCNTENA_Msk;

  HAL_ADCEx_Calibration_Start(&hadc1, ADC_CALIB_OFFSET, ADC_SINGLE_ENDED);
  HAL_ADC_Start_DMA(&hadc1, (uint32_t *)dma_buffer, DMA_BUFFER_SIZE);

  snprintf(uart_text, sizeof(uart_text),
           "\r\nFS %d Hz | BLOCK %d | FRAME %d | BINS %d %d %d"
           " | CLOCK %lu Hz | FFT INIT %d\r\n",
           FS_HZ, BLOCK_SIZE, FRAME_BLOCKS, LOW_LAST_BIN, MID_LAST_BIN,
           ULTRA_LAST_BIN, SystemCoreClock, fourier_status);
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
      cycle_start     = DWT->CYCCNT;
      blocks_snapshot = blocks_ready;
      if ((blocks_snapshot - blocks_done) > 1)
      {
        count_lost += blocks_snapshot - blocks_done - 1;
      }
      blocks_done = blocks_snapshot;
      half_ready  = ((blocks_snapshot % 2) == 1) ? 0 : 1;
      half_start  = half_ready * BLOCK_SIZE;

      code_sum = 0;
      for (n = 0; n < BLOCK_SIZE; n++)
      {
        raw_code  = dma_buffer[half_start + n];
        code_sum += raw_code;
        if ((raw_code == 0) || (raw_code >= ADC_MAX_SCALE))
        {
          frame_clip_count++;
        }
      }
      block_mean = (float)code_sum / BLOCK_SIZE;

      for (n = 0; n < BLOCK_SIZE; n++)
      {
        center_code        = (float)dma_buffer[half_start + n] - block_mean;
        fourier_input[n]   = center_code * hann_window[n];
        frame_energy_time += center_code * center_code;
      }

      if (blocks_ready != blocks_snapshot)
      {
        count_late++;
      }

      arm_rfft_fast_f32(&fourier_instance, fourier_input, fourier_output, 0);

      for (k = 1; k <= ULTRA_LAST_BIN; k++)
      {
        bin_power = fourier_output[2 * k] * fourier_output[2 * k]
                  + fourier_output[2 * k + 1] * fourier_output[2 * k + 1];
        if (k <= LOW_LAST_BIN)
        {
          frame_power_low += bin_power;
        }
        else if (k <= MID_LAST_BIN)
        {
          frame_power_mid += bin_power;
        }
        else
        {
          frame_power_ultra += bin_power;
        }
      }
      frame_block_count++;

      cycle_block = DWT->CYCCNT - cycle_start;
      if (cycle_block > cycle_max)
      {
        cycle_max = cycle_block;
      }

      if (frame_block_count >= FRAME_BLOCKS)
      {
        rms_time  = sqrtf(frame_energy_time
                          / ((float)frame_block_count * BLOCK_SIZE));
        rms_low   = sqrtf(rms_scale * frame_power_low / frame_block_count);
        rms_mid   = sqrtf(rms_scale * frame_power_mid / frame_block_count);
        rms_ultra = sqrtf(rms_scale * frame_power_ultra / frame_block_count);

        snprintf(uart_text, sizeof(uart_text),
                 "blk %lu | time %lu.%02lu | low %lu.%02lu | mid %lu.%02lu"
                 " | ultra %lu.%02lu | lost %lu | late %lu | clip %lu"
                 " | cyc %lu\r\n",
                 blocks_done,
                 (uint32_t)(rms_time * 100.0f + 0.5f) / 100,
                 (uint32_t)(rms_time * 100.0f + 0.5f) % 100,
                 (uint32_t)(rms_low * 100.0f + 0.5f) / 100,
                 (uint32_t)(rms_low * 100.0f + 0.5f) % 100,
                 (uint32_t)(rms_mid * 100.0f + 0.5f) / 100,
                 (uint32_t)(rms_mid * 100.0f + 0.5f) % 100,
                 (uint32_t)(rms_ultra * 100.0f + 0.5f) / 100,
                 (uint32_t)(rms_ultra * 100.0f + 0.5f) % 100,
                 count_lost, count_late, frame_clip_count, cycle_max);
        HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                          strlen(uart_text), HAL_MAX_DELAY);

        frame_energy_time    = 0.0f;
        frame_power_low      = 0.0f;
        frame_power_mid      = 0.0f;
        frame_power_ultra    = 0.0f;
        frame_clip_count     = 0;
        frame_block_count    = 0;
        cycle_max            = 0;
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
