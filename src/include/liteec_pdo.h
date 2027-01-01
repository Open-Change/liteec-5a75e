/*
 * liteec_pdo.h - liteethercat EtherCAT slave PDO sözleşmesi (HEDEF v2)
 *
 * Bu başlık, LinuxCNC tarafındaki HAL bileşeni ile FPGA tarafındaki
 * liteethercat slave arasındaki process data (PDO) yerleşimini tanımlar.
 *
 * 2026-12-22 HEDEF TASARIM (soru.txt 2026-12-21):
 *   - 48+48 GPIO + user LED (T6) + reset (R7)
 *   - 5 PWM kanalı (3 + 2)
 *   - 4 Encoder, 4 StepGen, 1 Watchdog
 *   - RxPDO 64 bayt, TxPDO 64 bayt (SM2/SM3 boyutu DEĞİŞMEZ)
 *
 * Tasarım kararı:
 *   - Tüm çok baytlı alanlar EtherCAT standardına uygun olarak
 *     little-endian'dır.
 *   - Konum ve hız değerleri "count" (step/dir darbe) birimindedir.
 *     LinuxCNC [JOINT_x]SCALE değeri mm -> count dönüşümünü yapar.
 *
 * Lisans: GPL-3.0
 */

#ifndef LITEEC_PDO_H
#define LITEEC_PDO_H

#include <stdint.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define LITEEC_NUM_AXES        4
#define LITEEC_NUM_PWM         5
#define LITEEC_NUM_ENC         4
#define LITEEC_NUM_GPIO        48
#define LITEEC_RXPDO_SIZE      64
#define LITEEC_TXPDO_SIZE      64
/* 2026-12-23 DUZELTME: domain'de KULLANILAN (rezerve haric) byte sayisi.
 * IgH master domain offset'lerini slave config'teki PDO entry'lerden
 * hesaplar: RxPDO 43 byte (0..42), TxPDO 42 byte (43..84) -> domain 85 byte.
 * (ethercat domain: Size 85). Rezerve 21 byte domain'e DAHIL DEGILDIR.
 * 2026-12-26: pwm_invert (offset 42) eklendi -> RxPDO 42 -> 43 byte. */
#define LITEEC_RXPDO_USED_SIZE 43
#define LITEEC_TXPDO_USED_SIZE 42

/* control_word (RxPDO offset 0) */
#define LITEEC_CW_WD_ENABLE    (1u << 0)   /* watchdog etkin */
#define LITEEC_CW_WD_RESET     (1u << 1)   /* watchdog sifirla */
#define LITEEC_CW_GLOBAL_EN    (1u << 2)   /* global enable */

/* status_word (TxPDO offset 0) */
#define LITEEC_SW_WD_OK        (1u << 0)   /* watchdog besleniyor */
#define LITEEC_SW_WD_FAULT     (1u << 1)   /* watchdog hatasi */
#define LITEEC_SW_OP           (1u << 2)   /* slave OP durumunda */
#define LITEEC_SW_LINK0        (1u << 3)   /* port 0 link */
#define LITEEC_SW_LINK1        (1u << 4)   /* port 1 link */

/* enc_ctrl (RxPDO offset 40) */
#define LITEEC_ENC_RESET       (1u << 0)   /* encoder sayaci sifirla */
#define LITEEC_ENC_INDEX_EN    (1u << 1)   /* index arama */

/* dir / pulse (RxPDO offset 20 / 22) bit anlamlari */
#define LITEEC_DIR_STEP(n)     (1u << (n))        /* n = 0..3 stepgen */
#define LITEEC_DIR_PWM(n)      (1u << (4 + (n)))  /* n = 0..4 pwm */
#define LITEEC_PULSE_STEP(n)   (1u << (n))
#define LITEEC_PULSE_PWM(n)    (1u << (4 + (n)))

/* ------------------------------------------------------------------ */
/* PDO yapıları (dokümantasyon ve hizalama kontrolü için)             */
/* ------------------------------------------------------------------ */

typedef struct {
    uint16_t control_word;      /*  0: LITEEC_CW_* */
    uint8_t  gpio_out[6];       /*  2..7: 48 bit dijital cikis (J1..J8) */
    uint16_t pwm_duty[5];       /*  8..17: 5 x 16 bit PWM duty */
    uint8_t  pwm_enable;        /* 18: bit0..4 PWM enable */
    uint8_t  step_enable;       /* 19: bit0..3 StepGen enable */
    uint16_t dir;               /* 20..21: bit0..3 step, bit4..8 pwm */
    uint16_t pulse;             /* 22..23: bit0..3 step, bit4..8 pwm */
    int32_t  step_cmd[4];       /* 24..39: 4 x 32 bit (hiz/pozisyon) */
    uint16_t enc_ctrl;          /* 40..41: LITEEC_ENC_* */
    uint8_t  pwm_invert;        /* 42: bit0..4 PWM invert-output (litexcnc) */
    uint8_t  reserved[21];      /* 43..63 */
} liteec_rxpdo_t;               /* 64 bayt */

typedef struct {
    uint16_t status_word;       /*  0: LITEEC_SW_* */
    uint8_t  gpio_in[6];        /*  2..7: 48 bit dijital giris (J9..J16) */
    int32_t  enc_count[4];      /*  8..23: 4 x 32 bit encoder sayaci */
    int32_t  step_pos_fb[4];    /* 24..39: 4 x 32 bit StepGen pozisyon fb */
    uint16_t wd_counter;        /* 40..41: watchdog sayaci */
    uint8_t  reserved[22];      /* 42..63 */
} liteec_txpdo_t;               /* 64 bayt */

/* ------------------------------------------------------------------ */
/* Bayt ofsetleri                                                     */
/* ------------------------------------------------------------------ */

#define LITEEC_RX_CONTROL_WORD_OFFSET   0
#define LITEEC_RX_GPIO_OUT_OFFSET       2
#define LITEEC_RX_PWM_DUTY_OFFSET       8
#define LITEEC_RX_PWM_ENABLE_OFFSET     18
#define LITEEC_RX_STEP_ENABLE_OFFSET    19
#define LITEEC_RX_DIR_OFFSET            20
#define LITEEC_RX_PULSE_OFFSET          22
#define LITEEC_RX_STEP_CMD_OFFSET(i)    (24 + (i) * 4)
#define LITEEC_RX_ENC_CTRL_OFFSET       40
/* 2026-12-26 EKLEME (litexcnc pwm.py invert-output): bit0..4 = pwm-00..04 */
#define LITEEC_RX_PWM_INVERT_OFFSET     42

#define LITEEC_TX_STATUS_WORD_OFFSET    0
#define LITEEC_TX_GPIO_IN_OFFSET        2
#define LITEEC_TX_ENC_COUNT_OFFSET(i)   (8 + (i) * 4)
#define LITEEC_TX_STEP_POS_FB_OFFSET(i) (24 + (i) * 4)
#define LITEEC_TX_WD_COUNTER_OFFSET     40

/* ------------------------------------------------------------------ */
/* Little-endian yardımcıları                                         */
/* ------------------------------------------------------------------ */

static inline void liteec_put_u16_le(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
}

static inline void liteec_put_u32_le(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
    p[2] = (uint8_t)((v >> 16) & 0xffu);
    p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static inline uint16_t liteec_get_u16_le(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static inline uint32_t liteec_get_u32_le(const uint8_t *p)
{
    return ((uint32_t)p[0]) |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

/* ------------------------------------------------------------------ */
/* Paketleme / açma                                                   */
/* ------------------------------------------------------------------ */

static inline void liteec_pdo_pack_rx(uint8_t *buf, const liteec_rxpdo_t *rx)
{
    int i;
    memset(buf, 0, LITEEC_RXPDO_SIZE);
    liteec_put_u16_le(buf + LITEEC_RX_CONTROL_WORD_OFFSET, rx->control_word);
    memcpy(buf + LITEEC_RX_GPIO_OUT_OFFSET, rx->gpio_out, 6);
    for (i = 0; i < LITEEC_NUM_PWM; i++) {
        liteec_put_u16_le(buf + LITEEC_RX_PWM_DUTY_OFFSET + i * 2,
                          rx->pwm_duty[i]);
    }
    buf[LITEEC_RX_PWM_ENABLE_OFFSET]  = rx->pwm_enable;
    buf[LITEEC_RX_STEP_ENABLE_OFFSET] = rx->step_enable;
    liteec_put_u16_le(buf + LITEEC_RX_DIR_OFFSET, rx->dir);
    liteec_put_u16_le(buf + LITEEC_RX_PULSE_OFFSET, rx->pulse);
    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        liteec_put_u32_le(buf + LITEEC_RX_STEP_CMD_OFFSET(i),
                          (uint32_t)rx->step_cmd[i]);
    }
    liteec_put_u16_le(buf + LITEEC_RX_ENC_CTRL_OFFSET, rx->enc_ctrl);
    buf[LITEEC_RX_PWM_INVERT_OFFSET] = rx->pwm_invert;
}

static inline void liteec_pdo_unpack_rx(const uint8_t *buf, liteec_rxpdo_t *rx)
{
    int i;
    rx->control_word = liteec_get_u16_le(buf + LITEEC_RX_CONTROL_WORD_OFFSET);
    memcpy(rx->gpio_out, buf + LITEEC_RX_GPIO_OUT_OFFSET, 6);
    for (i = 0; i < LITEEC_NUM_PWM; i++) {
        rx->pwm_duty[i] = liteec_get_u16_le(buf + LITEEC_RX_PWM_DUTY_OFFSET + i * 2);
    }
    rx->pwm_enable  = buf[LITEEC_RX_PWM_ENABLE_OFFSET];
    rx->step_enable = buf[LITEEC_RX_STEP_ENABLE_OFFSET];
    rx->dir   = liteec_get_u16_le(buf + LITEEC_RX_DIR_OFFSET);
    rx->pulse = liteec_get_u16_le(buf + LITEEC_RX_PULSE_OFFSET);
    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        rx->step_cmd[i] = (int32_t)liteec_get_u32_le(
            buf + LITEEC_RX_STEP_CMD_OFFSET(i));
    }
    rx->enc_ctrl = liteec_get_u16_le(buf + LITEEC_RX_ENC_CTRL_OFFSET);
    rx->pwm_invert = buf[LITEEC_RX_PWM_INVERT_OFFSET];
}

static inline void liteec_pdo_pack_tx(uint8_t *buf, const liteec_txpdo_t *tx)
{
    int i;
    memset(buf, 0, LITEEC_TXPDO_SIZE);
    liteec_put_u16_le(buf + LITEEC_TX_STATUS_WORD_OFFSET, tx->status_word);
    memcpy(buf + LITEEC_TX_GPIO_IN_OFFSET, tx->gpio_in, 6);
    for (i = 0; i < LITEEC_NUM_ENC; i++) {
        liteec_put_u32_le(buf + LITEEC_TX_ENC_COUNT_OFFSET(i),
                          (uint32_t)tx->enc_count[i]);
    }
    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        liteec_put_u32_le(buf + LITEEC_TX_STEP_POS_FB_OFFSET(i),
                          (uint32_t)tx->step_pos_fb[i]);
    }
    liteec_put_u16_le(buf + LITEEC_TX_WD_COUNTER_OFFSET, tx->wd_counter);
}

static inline void liteec_pdo_unpack_tx(const uint8_t *buf, liteec_txpdo_t *tx)
{
    int i;
    tx->status_word = liteec_get_u16_le(buf + LITEEC_TX_STATUS_WORD_OFFSET);
    memcpy(tx->gpio_in, buf + LITEEC_TX_GPIO_IN_OFFSET, 6);
    for (i = 0; i < LITEEC_NUM_ENC; i++) {
        tx->enc_count[i] = (int32_t)liteec_get_u32_le(
            buf + LITEEC_TX_ENC_COUNT_OFFSET(i));
    }
    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        tx->step_pos_fb[i] = (int32_t)liteec_get_u32_le(
            buf + LITEEC_TX_STEP_POS_FB_OFFSET(i));
    }
    tx->wd_counter = liteec_get_u16_le(buf + LITEEC_TX_WD_COUNTER_OFFSET);
}

#ifdef __cplusplus
}
#endif

#endif /* LITEEC_PDO_H */
