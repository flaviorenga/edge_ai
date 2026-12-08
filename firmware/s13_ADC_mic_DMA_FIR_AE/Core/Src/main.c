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
#include "ae_fan.h"
#include "ae_norm.h"
#include "ae_test_vector.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

typedef struct
{
  uint32_t sync;
  uint32_t index;
  uint32_t cycles;
  uint32_t status;
  float    output[STAI_AE_FAN_OUT_1_SIZE];
} val_packet_t;

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define BLOCK_SIZE            2048
#define DMA_BUFFER_SIZE       (2 * BLOCK_SIZE)
#define ADC_MAX_SCALE         16383
#define SAMPLE_SCALE          4.0f
#define SAMPLE_LIMIT          32767.0f
#define FIR_STATE_SIZE        (FE_FIR_TAPS + BLOCK_SIZE - 1)

#define BLOCK_CYCLES          1310720U    /* 10.24 ms at 128 MHz */
#define REPORT_FRAMES         98          /* one text line ~ 1 s */
#define AE_WINDOW_SIZE        (AE_CONTEXT * AE_BANDS)
#define STAGE_COUNT           6           /* conv fir frame fft mel push */

#define AE_VAL                0           /* 1: windows from the Mac */
#define VAL_SYNC_WORD         0xC0DE5A1DU

#if (FE_HOP * FE_DECIM) != BLOCK_SIZE
#error "front_end.h does not match BLOCK_SIZE"
#endif
#if (AE_BANDS != FE_MEL_BANDS) || (AE_TEST_BANDS != FE_MEL_BANDS)
#error "ae_norm.h / ae_test_vector.h do not match front_end.h"
#endif
#if AE_WINDOW_SIZE != STAI_AE_FAN_IN_1_SIZE
#error "ae_norm.h does not match the network input"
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

int16_t                       hop_last[FE_HOP];
int16_t                       hop_now[FE_HOP];
float                         frame_input[FE_FRAME];
float                         fourier_output[FE_FRAME];
float                         bin_power[FE_MEL_BINS];
float                         mel_frame[FE_MEL_BANDS];
arm_rfft_fast_instance_f32    fourier_instance;
arm_matrix_instance_f32       mel_matrix;

DMA_HandleTypeDef             dma_channel;
DMA_QListTypeDef              dma_queue;
DMA_NodeTypeDef               dma_node;
DMA_NodeConfTypeDef           dma_node_config;

volatile uint32_t             blocks_ready = 0;

STAI_ALIGNED(STAI_AE_FAN_CONTEXT_ALIGNMENT)
stai_network                  ae_context[STAI_AE_FAN_CONTEXT_SIZE];
STAI_ALIGNED(STAI_AE_FAN_ACTIVATION_1_ALIGNMENT)
uint8_t                       ae_activations[STAI_AE_FAN_ACTIVATION_1_SIZE_BYTES];
stai_ptr                      ae_buffers[STAI_AE_FAN_ACTIVATIONS_NUM];
stai_ptr                      ae_inputs[STAI_AE_FAN_IN_NUM];
stai_ptr                      ae_outputs[STAI_AE_FAN_OUT_NUM];

float                         ae_window[AE_WINDOW_SIZE];
uint32_t                      ae_frames  = 0;
uint32_t                      ae_status  = 0;
uint32_t                      ae_cycles  = 0;

uint32_t                      stage_mark = 0;
uint32_t                      stage_max[STAGE_COUNT];

val_packet_t                  val_packet;

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

float ae_window_push(const float *mel);
void  stage_end(uint32_t stage);
/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* cycles since the last mark -> keep the largest value of this stage */
void stage_end(uint32_t stage)
{
  uint32_t now = DWT->CYCCNT;

  if ((now - stage_mark) > stage_max[stage])
  {
    stage_max[stage] = now - stage_mark;
  }
  stage_mark = now;
}

/* one raw log-Mel frame in -> scale it, put it at the end of the
   window, run the network -> mean square error (-1: window not full) */
float ae_window_push(const float *mel)
{
  uint16_t n;
  uint32_t cycle_start;
  float   *ae_output;
  float    error;
  float    error_sum = 0.0f;

  memmove(ae_window, &ae_window[AE_BANDS],
          (AE_WINDOW_SIZE - AE_BANDS) * sizeof(float));
  for (n = 0; n < AE_BANDS; n++)
  {
    ae_window[AE_WINDOW_SIZE - AE_BANDS + n] =
      (mel[n] - ae_band_mean[n]) / ae_band_std[n];
  }

  ae_frames++;
  if (ae_frames < AE_CONTEXT)
  {
    return -1.0f;
  }

  memcpy(ae_inputs[0], ae_window, sizeof(ae_window));
  cycle_start = DWT->CYCCNT;
  ae_status   = stai_ae_fan_run(ae_context, STAI_MODE_SYNC);
  ae_cycles   = DWT->CYCCNT - cycle_start;

  ae_output = (float *)ae_outputs[0];
  for (n = 0; n < AE_WINDOW_SIZE; n++)
  {
    error      = ae_output[n] - ae_window[n];
    error_sum += error * error;
  }
  return error_sum / AE_WINDOW_SIZE;
}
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

  uint32_t blocks_snapshot;
  uint32_t blocks_done          = 0;
  uint32_t blocks_lost          = 0;
  uint32_t half_start;
  uint32_t raw_code;
  uint32_t clip_count           = 0;
  uint32_t hop_count            = 0;

  uint32_t cycle_start;
  uint32_t cycle_last;
  uint32_t cycle_max            = 0;
  uint32_t ae_cycles_max        = 0;

  uint32_t report_frames        = 0;
  uint32_t report_count         = 0;
  uint32_t test_windows         = 0;
  uint32_t alarm_now;
  uint32_t alarm_count          = 0;
  uint32_t ae_codes[5];
  stai_size ae_count;

  float    sample;
  float    frame_mean;
  float    score;
  float    score_sum            = 0.0f;
  float    score_max            = 0.0f;
  float    diff;
  float    diff_max             = 0.0f;
  float    error;
  float    error_sum            = 0.0f;
  float   *ae_output;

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
  arm_rfft_fast_init_f32(&fourier_instance, FE_FRAME);
  arm_mat_init_f32(&mel_matrix, FE_MEL_BANDS, FE_MEL_BINS,
                   (float32_t *)fe_mel);

  ICACHE->CR |= ICACHE_CR_EN;

#if defined(DCB)
  DCB->DEMCR |= DCB_DEMCR_TRCENA_Msk;
#else
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
#endif
  DWT->CYCCNT  = 0;
  DWT->CTRL   |= DWT_CTRL_CYCCNTENA_Msk;

  /* network: runtime, context, work memory, input and output address */
  __HAL_RCC_CRC_CLK_ENABLE();

  ae_buffers[0] = ae_activations;
  ae_codes[0]   = stai_runtime_init();
  ae_codes[1]   = stai_ae_fan_init(ae_context);
  ae_codes[2]   = stai_ae_fan_set_activations(ae_context, ae_buffers,
                                              STAI_AE_FAN_ACTIVATIONS_NUM);
  ae_codes[3]   = stai_ae_fan_get_inputs(ae_context, ae_inputs,
                                         &ae_count);
  ae_codes[4]   = stai_ae_fan_get_outputs(ae_context, ae_outputs,
                                          &ae_count);

  snprintf(uart_text, sizeof(uart_text),
           "\r\nS13 | CLOCK %lu Hz | FIR INIT %d | AE INIT 0x%lx 0x%lx"
           " 0x%lx 0x%lx 0x%lx | THR %.4f\r\n",
           SystemCoreClock, fir_status, ae_codes[0], ae_codes[1],
           ae_codes[2], ae_codes[3], ae_codes[4], (double)AE_THRESHOLD);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  /* test 1: one window from the Mac -> same output as int8 ONNX */
  memcpy(ae_inputs[0], ae_test_input, sizeof(ae_test_input));
  ae_status = stai_ae_fan_run(ae_context, STAI_MODE_SYNC);
  ae_output = (float *)ae_outputs[0];
  for (n = 0; n < AE_TEST_SIZE; n++)
  {
    diff = fabsf(ae_output[n] - ae_test_output[n]);
    if (diff > diff_max)
    {
      diff_max = diff;
    }
    error      = ae_output[n] - ae_test_input[n];
    error_sum += error * error;
  }
  snprintf(uart_text, sizeof(uart_text),
           "TEST1 | status 0x%lx | out diff %.6f | score %.6f"
           " | ref %.6f\r\n",
           ae_status, (double)diff_max,
           (double)(error_sum / AE_TEST_SIZE), (double)AE_TEST_SCORE);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  /* test 2: raw log-Mel frames from the Mac -> same path as live */
  ae_frames = 0;
  for (n = 0; n < AE_TEST_FRAMES; n++)
  {
    score = ae_window_push(ae_test_mel[n]);
    if (score >= 0.0f)
    {
      score_sum += score;
      test_windows++;
    }
  }
  snprintf(uart_text, sizeof(uart_text),
           "TEST2 | status 0x%lx | windows %lu | score %.6f"
           " | ref %.6f | ae cycles %lu\r\n",
           ae_status, test_windows, (double)(score_sum / test_windows),
           (double)AE_TEST_CLIP_SCORE, ae_cycles);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

#if AE_VAL
  /* validation: window in (1280 B) -> run -> packet out (1296 B) */
  val_packet.sync  = VAL_SYNC_WORD;
  val_packet.index = 0;
  snprintf(uart_text, sizeof(uart_text),
           "VAL   | ready | in %u B | out %u B\r\n",
           (unsigned int)STAI_AE_FAN_IN_1_SIZE_BYTES,
           (unsigned int)sizeof(val_packet));
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  while (1)
  {
    if (HAL_UART_Receive(&huart2, ae_inputs[0],
                         STAI_AE_FAN_IN_1_SIZE_BYTES,
                         HAL_MAX_DELAY) == HAL_OK)
    {
      cycle_start        = DWT->CYCCNT;
      val_packet.status  = stai_ae_fan_run(ae_context, STAI_MODE_SYNC);
      val_packet.cycles  = DWT->CYCCNT - cycle_start;
      memcpy(val_packet.output, ae_outputs[0], sizeof(val_packet.output));
      HAL_UART_Transmit(&huart2, (uint8_t *)&val_packet,
                        sizeof(val_packet), HAL_MAX_DELAY);
      val_packet.index++;
    }
  }
#endif

  /* live: empty window, then ADC + DMA + timer */
  ae_frames = 0;
  score_sum = 0.0f;

  HAL_ADCEx_Calibration_Start(&hadc1, ADC_CALIB_OFFSET, ADC_SINGLE_ENDED);
  HAL_ADC_Start_DMA(&hadc1, (uint32_t *)dma_buffer, DMA_BUFFER_SIZE);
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
      stage_mark      = cycle_start;
      blocks_snapshot = blocks_ready;
      if ((blocks_snapshot - blocks_done) > 1)
      {
        blocks_lost += blocks_snapshot - blocks_done - 1;
      }
      blocks_done     = blocks_snapshot;
      half_ready      = ((blocks_snapshot % 2) == 1) ? 0 : 1;
      half_start      = half_ready * BLOCK_SIZE;

      /* ADC codes -> float around zero, count codes at the rails */
      for (n = 0; n < BLOCK_SIZE; n++)
      {
        raw_code     = dma_buffer[half_start + n];
        fir_input[n] = (float)raw_code - FE_ADC_MID_CODE;
        if ((raw_code == 0) || (raw_code >= ADC_MAX_SCALE))
        {
          clip_count++;
        }
      }
      stage_end(0);

      arm_fir_decimate_f32(&fir_instance, fir_input, fir_output, BLOCK_SIZE);

      /* 256 samples at 25 kHz -> int16 as in the s12 WAV files */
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
        hop_now[n] = (int16_t)lrintf(sample);
      }
      hop_count++;
      stage_end(1);

      /* frame = last hop + this hop -> log-Mel -> network */
      if (hop_count >= 2)
      {
        for (n = 0; n < FE_HOP; n++)
        {
          frame_input[n]          = (float)hop_last[n] / SAMPLE_SCALE;
          frame_input[FE_HOP + n] = (float)hop_now[n] / SAMPLE_SCALE;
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
        stage_end(2);

        arm_rfft_fast_f32(&fourier_instance, frame_input, fourier_output, 0);
        stage_end(3);

        bin_power[0]            = fourier_output[0] * fourier_output[0];
        bin_power[FE_FRAME / 2] = fourier_output[1] * fourier_output[1];
        for (n = 1; n < FE_FRAME / 2; n++)
        {
          bin_power[n] = fourier_output[2 * n] * fourier_output[2 * n]
                       + fourier_output[2 * n + 1] * fourier_output[2 * n + 1];
        }

        arm_mat_vec_mult_f32(&mel_matrix, bin_power, mel_frame);
        for (n = 0; n < FE_MEL_BANDS; n++)
        {
          mel_frame[n] = logf(mel_frame[n] + FE_LOG_FLOOR);
        }
        stage_end(4);

        score = ae_window_push(mel_frame);
        stage_end(5);
        if (score >= 0.0f)
        {
          score_sum += score;
          if (score > score_max)
          {
            score_max = score;
          }
          if (ae_cycles > ae_cycles_max)
          {
            ae_cycles_max = ae_cycles;
          }
          report_frames++;
        }
      }
      memcpy(hop_last, hop_now, sizeof(hop_last));

      cycle_last = DWT->CYCCNT - cycle_start;
      if (cycle_last > cycle_max)
      {
        cycle_max = cycle_last;
      }

      /* one text line every REPORT_FRAMES windows (~1 s) */
      if (report_frames == REPORT_FRAMES)
      {
        report_count++;
        alarm_now = ((score_sum / REPORT_FRAMES) > AE_THRESHOLD) ? 1 : 0;
        alarm_count += alarm_now;
        snprintf(uart_text, sizeof(uart_text),
                 "AE    | %4lu | status 0x%lx | score %.4f | max %.4f"
                 " | ae %lu | block %lu | load %lu %% | lost %lu"
                 " | clips %lu | alarm %lu | alarms %lu\r\n",
                 report_count, ae_status,
                 (double)(score_sum / REPORT_FRAMES), (double)score_max,
                 ae_cycles_max, cycle_max,
                 (cycle_max * 100U) / BLOCK_CYCLES, blocks_lost,
                 clip_count, alarm_now, alarm_count);
        HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                          strlen(uart_text), HAL_MAX_DELAY);

        snprintf(uart_text, sizeof(uart_text),
                 "CYC   | %4lu | conv %lu | fir %lu | frame %lu | fft %lu"
                 " | mel %lu | push %lu\r\n",
                 report_count, stage_max[0], stage_max[1], stage_max[2],
                 stage_max[3], stage_max[4], stage_max[5]);
        HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                          strlen(uart_text), HAL_MAX_DELAY);

        memset(stage_max, 0, sizeof(stage_max));
        report_frames = 0;
        score_sum     = 0.0f;
        score_max     = 0.0f;
        ae_cycles_max = 0;
        cycle_max     = 0;
        clip_count    = 0;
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
