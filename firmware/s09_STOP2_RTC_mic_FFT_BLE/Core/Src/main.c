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
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

#include <stdio.h>
#include <string.h>
#include <math.h>
#include "arm_math.h"
#include "hci.h"
#include "hci_const.h"
#include "bluenrg_conf.h"
#include "bluenrg1_aci.h"
#include "bluenrg1_hci_le.h"
#include "bluenrg1_events.h"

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

#define SOURCE_RTC            1
#define SOURCE_BLE            2
#define BLE_VALUE_SIZE        20
#define UUID_SERVICE          0x01
#define UUID_RESULT           0x02
#define UUID_COMMAND          0x03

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

volatile uint8_t           block_ready     = 0;
volatile uint8_t           rtc_ready       = 0;
volatile uint8_t           command_ready   = 0;
volatile uint8_t           advertise_ready = 1;

uint16_t                   command_handle;

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

void ble_event_route(void *packet);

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
  uint8_t  ble_status;
  uint8_t  wake_source;
  uint8_t  hci_version;
  uint8_t  lmp_version;
  uint8_t  ble_value[BLE_VALUE_SIZE];
  uint8_t  local_name[4]  = {AD_TYPE_COMPLETE_LOCAL_NAME, 'S', '0', '9'};
  uint8_t  uuid_bytes[16] = {0x17, 0x0D, 0xF9, 0xC2, 0xA4, 0xB6, 0x31, 0x8E,
                             0x9F, 0x4D, 0x2E, 0x7C, 0x00, 0x00, 0x0B, 0x5A};

  uint16_t n;
  uint16_t k;
  uint16_t gap_handle;
  uint16_t name_handle;
  uint16_t appearance_handle;
  uint16_t service_handle;
  uint16_t result_handle;
  uint16_t hci_revision;
  uint16_t manufacturer;
  uint16_t lmp_subversion;

  uint32_t wake_count           = 0;
  uint32_t code_sum;
#if TEST_POWER
  uint32_t stop_flag;
  uint32_t stop_count           = 0;
  uint32_t sleep_count;
#endif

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

  Service_UUID_t service_uuid;
  Char_UUID_t    char_uuid;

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
           "\r\nS09 | FS %d Hz | BLOCK %d | BINS %d %d %d"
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

  hci_init(ble_event_route, NULL);
  ble_status  = hci_reset();
  HAL_Delay(2000);

  ble_status |= hci_read_local_version_information(&hci_version,
                                                   &hci_revision,
                                                   &lmp_version,
                                                   &manufacturer,
                                                   &lmp_subversion);
  ble_status |= aci_gatt_init();
  ble_status |= aci_gap_init(GAP_PERIPHERAL_ROLE, 0, sizeof(local_name) - 1,
                             &gap_handle, &name_handle, &appearance_handle);
  ble_status |= aci_gatt_update_char_value(gap_handle, name_handle, 0,
                                           sizeof(local_name) - 1,
                                           &local_name[1]);

  uuid_bytes[12] = UUID_SERVICE;
  memcpy(service_uuid.Service_UUID_128, uuid_bytes, 16);
  ble_status |= aci_gatt_add_service(UUID_TYPE_128, &service_uuid,
                                     PRIMARY_SERVICE, 7, &service_handle);

  uuid_bytes[12] = UUID_RESULT;
  memcpy(char_uuid.Char_UUID_128, uuid_bytes, 16);
  ble_status |= aci_gatt_add_char(service_handle, UUID_TYPE_128, &char_uuid,
                                  BLE_VALUE_SIZE,
                                  CHAR_PROP_READ | CHAR_PROP_NOTIFY,
                                  ATTR_PERMISSION_NONE,
                                  GATT_DONT_NOTIFY_EVENTS, 16, 0,
                                  &result_handle);

  uuid_bytes[12] = UUID_COMMAND;
  memcpy(char_uuid.Char_UUID_128, uuid_bytes, 16);
  ble_status |= aci_gatt_add_char(service_handle, UUID_TYPE_128, &char_uuid,
                                  1,
                                  CHAR_PROP_WRITE
                                  | CHAR_PROP_WRITE_WITHOUT_RESP,
                                  ATTR_PERMISSION_NONE,
                                  GATT_NOTIFY_ATTRIBUTE_WRITE, 16, 0,
                                  &command_handle);

  snprintf(uart_text, sizeof(uart_text),
           "ble | init %02X | rev %04X | sub %04X | manuf %04X\r\n",
           ble_status, hci_revision, lmp_subversion, manufacturer);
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

    if (advertise_ready != 0)
    {
      advertise_ready = 0;
      aci_gap_set_discoverable(ADV_DATA_TYPE, ADV_INTERV_MIN, ADV_INTERV_MAX,
                               STATIC_RANDOM_ADDR, NO_WHITE_LIST_USE,
                               sizeof(local_name), local_name, 0, NULL,
                               0, 0);
    }

    __disable_irq();
    hci_user_evt_proc();
    while ((rtc_ready == 0) && (command_ready == 0))
    {
      HAL_SuspendTick();
      HAL_PWREx_EnterSTOP2Mode(PWR_STOPENTRY_WFI);
      SystemClock_Config();
      __enable_irq();
      __ISB();
      __disable_irq();
      hci_user_evt_proc();
#if TEST_POWER
      stop_count++;
#endif
    }
    __enable_irq();

    wake_source = (command_ready != 0) ? SOURCE_BLE : SOURCE_RTC;
    HAL_GPIO_WritePin(LDO_EN_GPIO_Port, LDO_EN_Pin, GPIO_PIN_SET);
    HAL_RTCEx_SetWakeUpTimer_IT(&hrtc, WARMUP_COUNT,
                                RTC_WAKEUPCLOCK_RTCCLK_DIV16, 0);
    rtc_ready = 0;

    __disable_irq();
    while (rtc_ready == 0)
    {
      HAL_SuspendTick();
      HAL_PWREx_EnterSTOP2Mode(PWR_STOPENTRY_WFI);
      SystemClock_Config();
      __enable_irq();
      __ISB();
      __disable_irq();
      hci_user_evt_proc();
#if TEST_POWER
      stop_count++;
#endif
    }
    __enable_irq();

    HAL_RTCEx_SetWakeUpTimer_IT(&hrtc, IDLE_COUNT,
                                RTC_WAKEUPCLOCK_RTCCLK_DIV16, 0);
    rtc_ready     = 0;
    command_ready = 0;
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

    memcpy(&ble_value[0],  &wake_count, 4);
    memcpy(&ble_value[4],  &rms_time,   4);
    memcpy(&ble_value[8],  &rms_low,    4);
    memcpy(&ble_value[12], &rms_mid,    4);
    memcpy(&ble_value[16], &rms_ultra,  4);
    ble_status = aci_gatt_update_char_value(service_handle, result_handle, 0,
                                            BLE_VALUE_SIZE, ble_value);

    snprintf(uart_text, sizeof(uart_text),
             "wake %lu | src %d | ble %02X | time %lu.%02lu | low %lu.%02lu"
             " | mid %lu.%02lu | ultra %lu.%02lu\r\n",
             wake_count, wake_source, ble_status,
             (uint32_t)(rms_time * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_time * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_low * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_low * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_mid * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_mid * 100.0f + 0.5f) % 100,
             (uint32_t)(rms_ultra * 100.0f + 0.5f) / 100,
             (uint32_t)(rms_ultra * 100.0f + 0.5f) % 100);
    HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                      strlen(uart_text), HAL_MAX_DELAY);
#if TEST_POWER
    snprintf(uart_text, sizeof(uart_text),
             "test | stop %lu | sleep %lu | rest %lu\r\n",
             stop_flag, sleep_count, stop_count);
    HAL_UART_Transmit(&huart2, (uint8_t *)uart_text,
                      strlen(uart_text), HAL_MAX_DELAY);
    stop_count = 0;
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
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI|RCC_OSCILLATORTYPE_HSE
                              |RCC_OSCILLATORTYPE_LSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.LSEState = RCC_LSE_ON;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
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

void HAL_RTCEx_WakeUpTimerEventCallback(RTC_HandleTypeDef *rtc_handle)
{
  UNUSED(rtc_handle);
  rtc_ready = 1;
}

void hci_disconnection_complete_event(uint8_t Status,
                                      uint16_t Connection_Handle,
                                      uint8_t Reason)
{
  UNUSED(Status);
  UNUSED(Connection_Handle);
  UNUSED(Reason);
  advertise_ready = 1;
}

void aci_gatt_attribute_modified_event(uint16_t Connection_Handle,
                                       uint16_t Attr_Handle,
                                       uint16_t Offset,
                                       uint16_t Attr_Data_Length,
                                       uint8_t Attr_Data[])
{
  UNUSED(Connection_Handle);
  UNUSED(Offset);
  UNUSED(Attr_Data_Length);
  UNUSED(Attr_Data);
  if (Attr_Handle == command_handle + 1)
  {
    command_ready = 1;
  }
}

void ble_event_route(void *packet)
{
  uint32_t           i;
  hci_spi_pckt      *hci_packet   = (hci_spi_pckt *)packet;
  hci_event_pckt    *event_packet = (hci_event_pckt *)hci_packet->data;
  evt_le_meta_event *meta_event   = (evt_le_meta_event *)event_packet->data;
  evt_blue_aci      *vendor_event = (evt_blue_aci *)event_packet->data;

  if (hci_packet->type == HCI_EVENT_PKT)
  {
    if (event_packet->evt == EVT_LE_META_EVENT)
    {
      for (i = 0; i < sizeof(hci_le_meta_events_table)
                      / sizeof(hci_le_meta_events_table[0]); i++)
      {
        if (meta_event->subevent == hci_le_meta_events_table[i].evt_code)
        {
          hci_le_meta_events_table[i].process((void *)meta_event->data);
        }
      }
    }
    else if (event_packet->evt == EVT_VENDOR)
    {
      for (i = 0; i < sizeof(hci_vendor_specific_events_table)
                      / sizeof(hci_vendor_specific_events_table[0]); i++)
      {
        if (vendor_event->ecode
            == hci_vendor_specific_events_table[i].evt_code)
        {
          hci_vendor_specific_events_table[i].process(
            (void *)vendor_event->data);
        }
      }
    }
    else
    {
      for (i = 0; i < sizeof(hci_events_table)
                      / sizeof(hci_events_table[0]); i++)
      {
        if (event_packet->evt == hci_events_table[i].evt_code)
        {
          hci_events_table[i].process((void *)event_packet->data);
        }
      }
    }
  }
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
