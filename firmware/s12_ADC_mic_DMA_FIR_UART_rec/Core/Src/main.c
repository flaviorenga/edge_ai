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
#include "front_end.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

typedef struct
{
  uint32_t sync;
  uint32_t block;
  uint32_t cycles;
  uint32_t clips;
  int16_t  samples[FE_HOP];
} rec_packet_t;

typedef struct
{
  uint32_t sync;
  uint32_t block;
  float    mel[FE_MEL_BANDS];
} mel_packet_t;

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define BLOCK_SIZE            2048
#define DMA_BUFFER_SIZE       (2 * BLOCK_SIZE)
#define ADC_MAX_SCALE         16383
#define SAMPLE_SCALE          4.0f
#define SAMPLE_LIMIT          32767.0f
#define SYNC_WORD             0xC0DEFACEU
#define FIR_STATE_SIZE        (FE_FIR_TAPS + BLOCK_SIZE - 1)

#define FRONT_END_TEST        0
#define TEST_EVERY_BLOCKS     97
#define MEL_SYNC_WORD         0xC0DEF00DU

#if (FE_HOP * FE_DECIM) != BLOCK_SIZE
#error "front_end.h does not match BLOCK_SIZE"
#endif

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

volatile uint16_t             dma_buffer[DMA_BUFFER_SIZE];

float                         fir_input[BLOCK_SIZE];
float                         fir_output[FE_HOP];
float                         fir_state[FIR_STATE_SIZE];
arm_fir_decimate_instance_f32 fir_instance;
rec_packet_t                  packet;

#if FRONT_END_TEST
int16_t                       hop_last[FE_HOP];
float                         frame_input[FE_FRAME];
float                         fourier_output[FE_FRAME];
float                         bin_power[FE_MEL_BINS];
arm_rfft_fast_instance_f32    fourier_instance;
arm_matrix_instance_f32       mel_matrix;
mel_packet_t                  mel_packet;
#endif

DMA_HandleTypeDef             dma_channel;
DMA_QListTypeDef              dma_queue;
DMA_NodeTypeDef               dma_node;
DMA_NodeConfTypeDef           dma_node_config;

volatile uint32_t             blocks_ready = 0;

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
  uint8_t  fir_status;

  uint16_t n;
#if FRONT_END_TEST
  uint16_t m;
  float    frame_mean;
#endif

  uint32_t blocks_snapshot;
  uint32_t blocks_done          = 0;
  uint32_t half_start;
  uint32_t raw_code;
  uint32_t clip_count;

  uint32_t cycle_start;
  uint32_t cycle_last           = 0;

  float    sample;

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

  fir_status = (uint8_t)arm_fir_decimate_init_f32(&fir_instance, FE_FIR_TAPS,
                                                  FE_DECIM, fe_fir_taps,
                                                  fir_state, BLOCK_SIZE);
  packet.sync = SYNC_WORD;

#if FRONT_END_TEST
  arm_rfft_fast_init_f32(&fourier_instance, FE_FRAME);
  arm_mat_init_f32(&mel_matrix, FE_MEL_BANDS, FE_MEL_BINS,
                   (float32_t *)fe_mel);
  mel_packet.sync = MEL_SYNC_WORD;
#endif

  ICACHE->CR |= ICACHE_CR_EN;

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
           "\r\nS12 | FS %d Hz | DECIM %d | TAPS %d | PACKET %u B"
           " | CLOCK %lu Hz | FIR INIT %d | TEST %d\r\n",
           FE_FS_HZ, FE_DECIM, FE_FIR_TAPS, (unsigned int)sizeof(packet),
           SystemCoreClock, fir_status, FRONT_END_TEST);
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
      blocks_done     = blocks_snapshot;
      half_ready      = ((blocks_snapshot % 2) == 1) ? 0 : 1;
      half_start      = half_ready * BLOCK_SIZE;

      clip_count = 0;
      for (n = 0; n < BLOCK_SIZE; n++)
      {
        raw_code     = dma_buffer[half_start + n];
        fir_input[n] = (float)raw_code - FE_ADC_MID_CODE;
        if ((raw_code == 0) || (raw_code >= ADC_MAX_SCALE))
        {
          clip_count++;
        }
      }

      arm_fir_decimate_f32(&fir_instance, fir_input, fir_output, BLOCK_SIZE);

      for (n = 0; n < FE_HOP; n++)
      {
        sample = SAMPLE_SCALE * fir_output[n];
        if (sample > SAMPLE_LIMIT)
        {
          sample = SAMPLE_LIMIT;
        }
        else if (sample < -SAMPLE_LIMIT)
        {
          sample = -SAMPLE_LIMIT;
        }
        packet.samples[n] = (int16_t)lrintf(sample);
      }

      packet.block  = blocks_snapshot;
      packet.cycles = cycle_last;
      packet.clips  = clip_count;
      HAL_UART_Transmit(&huart2, (uint8_t *)&packet, sizeof(packet),
                        HAL_MAX_DELAY);

#if FRONT_END_TEST
      if ((blocks_snapshot % TEST_EVERY_BLOCKS) == 0)
      {
        for (n = 0; n < FE_HOP; n++)
        {
          frame_input[n]          = (float)hop_last[n] / SAMPLE_SCALE;
          frame_input[FE_HOP + n] = (float)packet.samples[n] / SAMPLE_SCALE;
        }

        frame_mean = 0.0f;
        for (n = 0; n < FE_FRAME; n++)
        {
          frame_mean += frame_input[n];
        }
        frame_mean /= FE_FRAME;
        for (n = 0; n < FE_FRAME; n++)
        {
          frame_input[n] = (frame_input[n] - frame_mean) * fe_hann[n];
        }

        arm_rfft_fast_f32(&fourier_instance, frame_input, fourier_output, 0);

        bin_power[0]            = fourier_output[0] * fourier_output[0];
        bin_power[FE_FRAME / 2] = fourier_output[1] * fourier_output[1];
        for (n = 1; n < FE_FRAME / 2; n++)
        {
          bin_power[n] = fourier_output[2 * n] * fourier_output[2 * n]
                       + fourier_output[2 * n + 1] * fourier_output[2 * n + 1];
        }

        arm_mat_vec_mult_f32(&mel_matrix, bin_power, mel_packet.mel);
        for (m = 0; m < FE_MEL_BANDS; m++)
        {
          mel_packet.mel[m] = logf(mel_packet.mel[m] + FE_LOG_FLOOR);
        }

        mel_packet.block = blocks_snapshot;
        HAL_UART_Transmit(&huart2, (uint8_t *)&mel_packet,
                          sizeof(mel_packet), HAL_MAX_DELAY);
      }
      memcpy(hop_last, packet.samples, sizeof(hop_last));
#endif

      cycle_last = DWT->CYCCNT - cycle_start;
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
