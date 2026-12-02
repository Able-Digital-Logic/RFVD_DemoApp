/* host stub: only what ui.c uses for the reset flags */
#pragma once
#include <stdint.h>
typedef struct { volatile uint32_t RSR; } RCC_TypeDef;
extern RCC_TypeDef host_rcc;
#define RCC (&host_rcc)
#define RCC_RSR_PORRSTF   (1u << 23)
#define RCC_RSR_BORRSTF   (1u << 21)
#define RCC_RSR_PINRSTF   (1u << 22)
#define RCC_RSR_SFTRSTF   (1u << 24)
#define RCC_RSR_IWDG1RSTF (1u << 26)
#define RCC_RSR_WWDG1RSTF (1u << 28)
#define RCC_RSR_RMVF      (1u << 16)
#define __HAL_RCC_GET_FLAG(x) 0
