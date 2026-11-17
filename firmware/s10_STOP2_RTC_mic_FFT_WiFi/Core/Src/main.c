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
#include "rtc.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

#include <stdio.h>
#include <string.h>
#include <math.h>
#include "mx_wifi.h"
#include "io_pattern/mx_wifi_io.h"
#include "arm_math.h"
#include "wifi_config.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

#define FS_HZ                 200000
#define BLOCK_SIZE            2048
#define HANN_MEAN_SQUARE      0.375f

#define LOW_EDGE_HZ           4000
#define MID_EDGE_HZ           20000
#define ULTRA_EDGE_HZ         80000
#define LOW_LAST_BIN          ((LOW_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)
#define MID_LAST_BIN          ((MID_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)
#define ULTRA_LAST_BIN        ((ULTRA_EDGE_HZ * BLOCK_SIZE - 1) / FS_HZ)

#define PERIOD_MS             10000
#define WARMUP_MS             500
#define RTC_TICK_HZ           2048
#define WARMUP_COUNT          ((WARMUP_MS * RTC_TICK_HZ) / 1000 - 1)
#define IDLE_COUNT            (((PERIOD_MS - WARMUP_MS) * RTC_TICK_HZ) \
                               / 1000 - 1)

#define TEST_POWER            0

#define RESULT_SIZE           20
#define WIFI_IP_TRIES         40
#define WIFI_EXTI_LINES       (EXTI_IMR1_IM7 | EXTI_IMR1_IM15)
#define WIFI_EXTI_PENDING     (EXTI_RPR1_RPIF7 | EXTI_RPR1_RPIF15)

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

volatile uint16_t          dma_buffer[BLOCK_SIZE];

float                      fourier_input[BLOCK_SIZE];
float                      fourier_output[BLOCK_SIZE];
float                      hann_window[BLOCK_SIZE];
arm_rfft_fast_instance_f32 fourier_instance;

DMA_HandleTypeDef          dma_channel;

volatile uint8_t           block_ready = 0;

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

  uint8_t  fourier_status;
  uint8_t  wifi_status          = 0;
  uint8_t  wifi_ip[4]           = {0};
  uint8_t  dest_ip[4]           = WIFI_DEST_IP;
  uint8_t  wifi_data[RESULT_SIZE];

  uint16_t n;
  uint16_t k;

  uint32_t wake_count           = 0;
  uint32_t code_sum;
#if TEST_POWER
  uint32_t stop_flag;
  uint32_t sleep_count;
  uint32_t wifi_irq;
#endif

  int32_t  wifi_socket          = -1;
  int32_t  wifi_sent;

  float    block_mean;
  float    center_code;
  float    bin_power;
  float    rms_scale;
  float    energy_time;
  float    power_low;
  float    power_mid;
  float    power_ultra;
  float    rms_time;
  float    rms_low;
  float    rms_mid;
  float    rms_ultra;

  char     uart_text[160];

  void              *wifi_context;
  MX_WIFIObject_t   *wifi_obj;
  struct sockaddr_in dest_addr  = {0};

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  HAL_PWR_EnableBkUpAccess();
  if (__HAL_RCC_GET_FLAG(RCC_FLAG_LSERDY) == 0)
  {
    __HAL_RCC_LSEDRIVE_CONFIG(RCC_LSEDRIVE_MEDIUMHIGH);
    __HAL_RCC_LSE_CONFIG(RCC_LSE_ON);
    while (__HAL_RCC_GET_FLAG(RCC_FLAG_LSERDY) == 0)
    {
    }
  }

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
  MX_RTC_Init();
  MX_SPI1_Init();
  /* USER CODE BEGIN 2 */

  EXTI->IMR1 = 0;
  __HAL_RCC_RTCAPB_CLKAM_ENABLE();
  __HAL_RCC_GPDMA1_CLK_ENABLE();

  dma_channel.Instance                    = GPDMA1_Channel0;
  dma_channel.Init.Request                = GPDMA1_REQUEST_ADC1;
  dma_channel.Init.BlkHWRequest           = DMA_BREQ_SINGLE_BURST;
  dma_channel.Init.Direction              = DMA_PERIPH_TO_MEMORY;
  dma_channel.Init.SrcInc                 = DMA_SINC_FIXED;
  dma_channel.Init.DestInc                = DMA_DINC_INCREMENTED;
  dma_channel.Init.SrcDataWidth           = DMA_SRC_DATAWIDTH_HALFWORD;
  dma_channel.Init.DestDataWidth          = DMA_DEST_DATAWIDTH_HALFWORD;
  dma_channel.Init.Priority               = DMA_HIGH_PRIORITY;
  dma_channel.Init.SrcBurstLength         = 1;
  dma_channel.Init.DestBurstLength        = 1;
  dma_channel.Init.TransferAllocatedPort  = DMA_SRC_ALLOCATED_PORT0
                                          | DMA_DEST_ALLOCATED_PORT1;
  dma_channel.Init.TransferEventMode      = DMA_TCEM_BLOCK_TRANSFER;
  dma_channel.Init.Mode                   = DMA_NORMAL;
  HAL_DMA_Init(&dma_channel);

  HAL_NVIC_SetPriority(GPDMA1_Channel0_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(GPDMA1_Channel0_IRQn);

  for (n = 0; n < BLOCK_SIZE; n++)
  {
    hann_window[n] = 0.5f - 0.5f * cosf(2.0f * PI * n / BLOCK_SIZE);
  }
  fourier_status = (uint8_t)arm_rfft_fast_init_f32(&fourier_instance,
                                                   BLOCK_SIZE);
  rms_scale      = 2.0f / ((float)BLOCK_SIZE * BLOCK_SIZE
                           * HANN_MEAN_SQUARE);

  snprintf(uart_text, sizeof(uart_text),
           "\r\nS10 | FS %d Hz | BLOCK %d | BINS %d %d %d"
           " | PERIOD %d ms | WARMUP %d ms | FFT INIT %d\r\n",
           FS_HZ, BLOCK_SIZE, LOW_LAST_BIN, MID_LAST_BIN, ULTRA_LAST_BIN,
           PERIOD_MS, WARMUP_MS, fourier_status);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

#if TEST_POWER
  snprintf(uart_text, sizeof(uart_text), "test | lsedrv %lu\r\n",
           (RCC->BDCR & RCC_BDCR_LSEDRV) >> RCC_BDCR_LSEDRV_Pos);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);
#endif

  dest_addr.sin_len    = sizeof(dest_addr);
  dest_addr.sin_family = AF_INET;
  dest_addr.sin_port   = (uint16_t)((WIFI_DEST_PORT >> 8)
                                    | ((WIFI_DEST_PORT & 0xFF) << 8));
  memcpy(&dest_addr.sin_addr.s_addr, dest_ip, 4);

  wifi_obj = wifi_obj_get();
  EXTI->IMR1 |= WIFI_EXTI_LINES;
  if (mxwifi_probe(&wifi_context) != 0)
  {
    wifi_status = 1;
  }
  else if (MX_WIFI_HardResetModule(wifi_obj) != MX_WIFI_STATUS_OK)
  {
    wifi_status = 2;
  }
  else if (MX_WIFI_Init(wifi_obj) != MX_WIFI_STATUS_OK)
  {
    wifi_status = 3;
  }
  else if (MX_WIFI_Connect(wifi_obj, WIFI_SSID, WIFI_PASSWORD,
                           MX_WIFI_SEC_AUTO) != MX_WIFI_STATUS_OK)
  {
    wifi_status = 4;
  }
  else
  {
    for (n = 0; n < WIFI_IP_TRIES; n++)
    {
      MX_WIFI_IO_YIELD(wifi_obj, 500);
      if ((MX_WIFI_GetIPAddress(wifi_obj, wifi_ip, MC_STATION)
           == MX_WIFI_STATUS_OK) && (wifi_ip[0] != 0))
      {
        break;
      }
    }
    if (n == WIFI_IP_TRIES)
    {
      wifi_status = 5;
    }
  }
  if (wifi_status == 0)
  {
    wifi_socket = MX_WIFI_Socket_create(wifi_obj, AF_INET, SOCK_DGRAM,
                                        IPPROTO_UDP);
    if (wifi_socket < 0)
    {
      wifi_status = 6;
    }
  }
  if (wifi_status == 0)
  {
    if (MX_WIFI_station_powersave(wifi_obj, 1) != MX_WIFI_STATUS_OK)
    {
      wifi_status = 7;
    }
  }
  EXTI->IMR1 &= ~WIFI_EXTI_LINES;

  snprintf(uart_text, sizeof(uart_text),
           "wifi | init %02X | fw %s | ip %u.%u.%u.%u"
           " | to %u.%u.%u.%u:%u\r\n",
           wifi_status, (char *)wifi_obj->SysInfo.FW_Rev,
           wifi_ip[0], wifi_ip[1], wifi_ip[2], wifi_ip[3],
           dest_ip[0], dest_ip[1], dest_ip[2], dest_ip[3], WIFI_DEST_PORT);
  HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                    strlen(uart_text), HAL_MAX_DELAY);

  HAL_ADC_DeInit(&hadc1);
  HAL_PWREx_DisableVddA();
  HAL_GPIO_WritePin(LDO_EN_GPIO_Port, LDO_EN_Pin, GPIO_PIN_RESET);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    HAL_SuspendTick();
    HAL_PWREx_EnterSTOP2Mode(PWR_STOPENTRY_WFI);

    HAL_GPIO_WritePin(LDO_EN_GPIO_Port, LDO_EN_Pin, GPIO_PIN_SET);
    HAL_RTCEx_SetWakeUpTimer_IT(&hrtc, WARMUP_COUNT,
                                RTC_WAKEUPCLOCK_RTCCLK_DIV16, 0);
    HAL_PWREx_EnterSTOP2Mode(PWR_STOPENTRY_WFI);

    HAL_RTCEx_SetWakeUpTimer_IT(&hrtc, IDLE_COUNT,
                                RTC_WAKEUPCLOCK_RTCCLK_DIV16, 0);
    SystemClock_Config();
#if TEST_POWER
    stop_flag   = ((PWR->SR & PWR_SR_STOPF) != 0) ? 1 : 0;
    PWR->SR     = PWR_SR_CSSF;
    sleep_count = 0;
#endif

    HAL_PWREx_EnableVddA();
    MX_ADC1_Init();
    __HAL_LINKDMA(&hadc1, DMA_Handle, dma_channel);
    HAL_ADCEx_Calibration_Start(&hadc1, ADC_CALIB_OFFSET, ADC_SINGLE_ENDED);

    block_ready = 0;
    HAL_ADC_Start_DMA(&hadc1, (uint32_t *)dma_buffer, BLOCK_SIZE);
    __HAL_DMA_DISABLE_IT(&dma_channel, DMA_IT_HT);
    HAL_SuspendTick();
    HAL_TIM_Base_Start(&htim6);

    __disable_irq();
    while (block_ready == 0)
    {
      __WFI();
      __enable_irq();
      __ISB();
      __disable_irq();
#if TEST_POWER
      sleep_count++;
#endif
    }
    __enable_irq();

    HAL_TIM_Base_Stop(&htim6);
    HAL_ResumeTick();
    HAL_ADC_DeInit(&hadc1);
    HAL_PWREx_DisableVddA();
    HAL_GPIO_WritePin(LDO_EN_GPIO_Port, LDO_EN_Pin, GPIO_PIN_RESET);

    code_sum = 0;
    for (n = 0; n < BLOCK_SIZE; n++)
    {
      code_sum += dma_buffer[n];
    }
    block_mean = (float)code_sum / BLOCK_SIZE;

    energy_time = 0.0f;
    for (n = 0; n < BLOCK_SIZE; n++)
    {
      center_code       = (float)dma_buffer[n] - block_mean;
      fourier_input[n]  = center_code * hann_window[n];
      energy_time      += center_code * center_code;
    }

    arm_rfft_fast_f32(&fourier_instance, fourier_input, fourier_output, 0);

    power_low   = 0.0f;
    power_mid   = 0.0f;
    power_ultra = 0.0f;
    for (k = 1; k <= ULTRA_LAST_BIN; k++)
    {
      bin_power = fourier_output[2 * k] * fourier_output[2 * k]
                + fourier_output[2 * k + 1] * fourier_output[2 * k + 1];
      if (k <= LOW_LAST_BIN)
      {
        power_low += bin_power;
      }
      else if (k <= MID_LAST_BIN)
      {
        power_mid += bin_power;
      }
      else
      {
        power_ultra += bin_power;
      }
    }

    rms_time  = sqrtf(energy_time / BLOCK_SIZE);
    rms_low   = sqrtf(rms_scale * power_low);
    rms_mid   = sqrtf(rms_scale * power_mid);
    rms_ultra = sqrtf(rms_scale * power_ultra);
    wake_count++;

    memcpy(&wifi_data[0],  &wake_count, 4);
    memcpy(&wifi_data[4],  &rms_time,   4);
    memcpy(&wifi_data[8],  &rms_low,    4);
    memcpy(&wifi_data[12], &rms_mid,    4);
    memcpy(&wifi_data[16], &rms_ultra,  4);

#if TEST_POWER
    wifi_irq = ((EXTI->RPR1 & WIFI_EXTI_PENDING) != 0) ? 1 : 0;
#endif
    EXTI->IMR1 |= WIFI_EXTI_LINES;
    wifi_sent = MX_WIFI_Socket_sendto(wifi_obj, wifi_socket, wifi_data,
                                      RESULT_SIZE, 0,
                                      (struct sockaddr *)&dest_addr,
                                      sizeof(dest_addr));
    EXTI->IMR1 &= ~WIFI_EXTI_LINES;

    snprintf(uart_text, sizeof(uart_text),
             "wake %lu | time %lu.%02lu | low %lu.%02lu | mid %lu.%02lu"
             " | ultra %lu.%02lu | wifi %ld\r\n",
             wake_count,
             (uint32_t)(rms_time * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_time * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_low * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_low * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_mid * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_mid * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_ultra * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_ultra * 100.0f + 0.5f) % 100,
             wifi_sent);
    HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                      strlen(uart_text), HAL_MAX_DELAY);
#if TEST_POWER
    snprintf(uart_text, sizeof(uart_text),
             "test | stop %lu | sleep %lu | irq %lu\r\n",
             stop_flag, sleep_count, wifi_irq);
    HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                      strlen(uart_text), HAL_MAX_DELAY);
#endif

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

  /** Configure LSE Drive Capability
  */
  HAL_PWR_EnableBkUpAccess();
  __HAL_RCC_LSEDRIVE_CONFIG(RCC_LSEDRIVE_LOW);

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE|RCC_OSCILLATORTYPE_LSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.LSEState = RCC_LSE_ON;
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

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1)
  {
    block_ready = 1;
  }
}

void GPDMA1_Channel0_IRQHandler(void)
{
  HAL_DMA_IRQHandler(&dma_channel);
}

void HAL_GPIO_EXTI_Rising_Callback(uint16_t GPIO_Pin)
{
  mxchip_WIFI_ISR(GPIO_Pin);
}

int __io_putchar(int ch)
{
  HAL_UART_Transmit(&huart2, (uint8_t *)&ch, 1, HAL_MAX_DELAY);
  return ch;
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
