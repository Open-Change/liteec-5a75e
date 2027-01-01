/*
 * liteec_core.h - liteethercat simülasyon çekirdeği
 *
 * Donanım olmadan LinuxCNC entegrasyonunu test edebilmek için
 * basit bir "ideal stepgen" slave modeli sağlar. Gerçek FPGA
 * slave'inin yerine geçmez; PDO sözleşmesini ve HAL pinlerinin
 * davranışını doğrulamak için kullanılır.
 *
 * Lisans: GPL-3.0
 */

#ifndef LITEEC_CORE_H
#define LITEEC_CORE_H

#include <stdint.h>
#include <string.h>
#include "liteec_pdo.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    double   position[LITEEC_NUM_AXES];   /* count (kesirli birikir) */
    double   velocity[LITEEC_NUM_AXES];   /* count/s */
    double   max_velocity[LITEEC_NUM_AXES];
    double   max_acceleration[LITEEC_NUM_AXES];
    uint8_t  gpio_in[6];                  /* 2026-12-22: 48 bit */
    uint16_t status_word;                 /* LITEEC_SW_* */
    int      enabled[LITEEC_NUM_AXES];
    int      fault[LITEEC_NUM_AXES];
    int      loopback;                    /* 1: gpio_in = gpio_out */
    double   dt;                          /* s */
} liteec_sim_t;

static inline double liteec_clampd(double v, double lo, double hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static inline int64_t liteec_round_i64(double v)
{
    return (int64_t)(v >= 0.0 ? (v + 0.5) : (v - 0.5));
}

static inline void liteec_sim_init(liteec_sim_t *sim, double dt)
{
    int i;
    memset(sim, 0, sizeof(*sim));
    sim->dt = (dt > 0.0) ? dt : 0.001;
    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        sim->max_velocity[i]     = 1.0e9;
        sim->max_acceleration[i] = 1.0e9;
    }
    sim->status_word = LITEEC_SW_OP | LITEEC_SW_WD_OK |
                       LITEEC_SW_LINK0 | LITEEC_SW_LINK1;
}

/*
 * Simüle edilen slave'i bir servo çevrimi ilerletir.
 * rx: master'dan gelen son RxPDO
 * tx: slave'in üreteceği TxPDO
 *
 * 2026-12-22 HEDEF: step_cmd tek alan (pozisyon komutu), step_pos_fb
 * pozisyon geri bildirimi. velocity-mode PDO'da yok (sim'de konum modu).
 */
static inline void liteec_sim_update(liteec_sim_t *sim,
                                     const liteec_rxpdo_t *rx,
                                     liteec_txpdo_t *tx)
{
    int i;
    double dt = (sim->dt > 0.0) ? sim->dt : 0.001;

    for (i = 0; i < LITEEC_NUM_AXES; i++) {
        int enable   = (rx->step_enable >> i) & 1;
        double v     = sim->velocity[i];
        double target_v = 0.0;
        double max_v = sim->max_velocity[i];
        double max_a = sim->max_acceleration[i];

        if (!enable) {
            sim->enabled[i] = 0;
            sim->velocity[i] = 0;
        } else {
            sim->enabled[i] = 1;

            {
                double err = (double)rx->step_cmd[i] - sim->position[i];
                if (err > -0.5 && err < 0.5) {
                    target_v = 0.0;
                } else {
                    target_v = err / dt;
                }
            }

            target_v = liteec_clampd(target_v, -max_v, max_v);

            {
                double dv = target_v - v;
                double max_dv = max_a * dt;
                if (dv > max_dv)  dv = max_dv;
                if (dv < -max_dv) dv = -max_dv;
                v += dv;
            }

            sim->velocity[i] = v;

            /* Konum modu: hedefi aşmadan ilerle */
            {
                double err = (double)rx->step_cmd[i] - sim->position[i];
                double step = v * dt;
                if (step > 0.0 && step > err) step = err;
                if (step < 0.0 && step < err) step = err;
                sim->position[i] += step;

                if (liteec_round_i64(sim->position[i]) == rx->step_cmd[i]) {
                    sim->position[i] = (double)rx->step_cmd[i];
                    sim->velocity[i] = 0.0;
                }
            }
        }

        tx->step_pos_fb[i] = (int32_t)liteec_round_i64(sim->position[i]);
    }

    if (sim->loopback) {
        memcpy(sim->gpio_in, rx->gpio_out, 6);
    }
    memcpy(tx->gpio_in, sim->gpio_in, 6);
    tx->status_word = sim->status_word;
    tx->wd_counter++;
}

#ifdef __cplusplus
}
#endif

#endif /* LITEEC_CORE_H */
