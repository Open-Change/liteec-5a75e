/*
 * liteec_sim.c - liteethercat userspace simülasyon bileşeni
 *
 * Gerçek FPGA/EtherCAT donanımı olmadan LinuxCNC HAL pinlerini ve
 * PDO sözleşmesini test etmek için kullanılır. Realtime liteec.comp
 * bileşeniyle aynı pin adlarını üretir; ancak kendi 1 kHz döngüsünü
 * çalıştırır ve servo thread'e eklenmez.
 *
 * Derleme:
 *   gcc -DULAPI -O2 -Wall -I/usr/include/linuxcnc -I../include \
 *       -o liteec_sim liteec_sim.c -llinuxcnchal -lpthread
 *
 * Yükleme:
 *   loadusr -W /yol/liteec_sim
 *
 * Lisans: GPL-3.0
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <unistd.h>
#include <time.h>

#include "hal.h"
#include "../include/liteec_pdo.h"
#include "../include/liteec_core.h"

typedef struct {
    hal_float_t *axis_position_cmd[LITEEC_NUM_AXES];
    hal_float_t *axis_velocity_cmd[LITEEC_NUM_AXES];
    hal_bit_t   *axis_enable[LITEEC_NUM_AXES];
    hal_bit_t   *axis_index_enable[LITEEC_NUM_AXES];
    hal_float_t *axis_position_fb[LITEEC_NUM_AXES];
    hal_float_t *axis_velocity_fb[LITEEC_NUM_AXES];
    hal_u32_t   *axis_status[LITEEC_NUM_AXES];

    hal_bit_t   *gpio_in[32];
    hal_bit_t   *gpio_out[32];

    hal_bit_t   *spindle_0_enable;
    hal_float_t *spindle_0_speed_cmd;
    hal_float_t *spindle_0_speed_fb;

    hal_bit_t   *connected;
    hal_u32_t   *op_state;
    hal_u32_t   *wkc;
    hal_bit_t   *error;
    hal_u32_t   *cycle_count;
} liteec_pins_t;

typedef struct {
    hal_float_t axis_scale[LITEEC_NUM_AXES];
    hal_float_t axis_max_velocity[LITEEC_NUM_AXES];
    hal_float_t axis_max_acceleration[LITEEC_NUM_AXES];
    hal_bit_t   axis_velocity_mode[LITEEC_NUM_AXES];
    hal_bit_t   axis_invert[LITEEC_NUM_AXES];
    hal_bit_t   gpio_invert_out[32];
    hal_float_t spindle_0_scale;
    hal_bit_t   sim_loopback;
    hal_bit_t   sim_run;
    hal_u32_t   watchdog_timeout_ms;
} liteec_params_t;

static volatile sig_atomic_t g_done = 0;

static void liteec_signal_handler(int sig)
{
    (void)sig;
    g_done = 1;
}

static int liteec_create_axis_pins(int comp_id,
                                   liteec_pins_t *pins,
                                   liteec_params_t *params)
{
    int j;

    for (j = 0; j < LITEEC_NUM_AXES; j++) {
        if (hal_pin_float_newf(HAL_IN, &pins->axis_position_cmd[j], comp_id,
                "liteec.axis-%02d-position-cmd", j) != 0) return -1;
        if (hal_pin_float_newf(HAL_IN, &pins->axis_velocity_cmd[j], comp_id,
                "liteec.axis-%02d-velocity-cmd", j) != 0) return -1;
        if (hal_pin_bit_newf(HAL_IN, &pins->axis_enable[j], comp_id,
                "liteec.axis-%02d-enable", j) != 0) return -1;
        if (hal_pin_bit_newf(HAL_IN, &pins->axis_index_enable[j], comp_id,
                "liteec.axis-%02d-index-enable", j) != 0) return -1;
        if (hal_pin_float_newf(HAL_OUT, &pins->axis_position_fb[j], comp_id,
                "liteec.axis-%02d-position-fb", j) != 0) return -1;
        if (hal_pin_float_newf(HAL_OUT, &pins->axis_velocity_fb[j], comp_id,
                "liteec.axis-%02d-velocity-fb", j) != 0) return -1;
        if (hal_pin_u32_newf(HAL_OUT, &pins->axis_status[j], comp_id,
                "liteec.axis-%02d-status", j) != 0) return -1;

        if (hal_param_float_newf(HAL_RW, &params->axis_scale[j], comp_id,
                "liteec.axis-%02d-scale", j) != 0) return -1;
        if (hal_param_float_newf(HAL_RW, &params->axis_max_velocity[j], comp_id,
                "liteec.axis-%02d-max-velocity", j) != 0) return -1;
        if (hal_param_float_newf(HAL_RW, &params->axis_max_acceleration[j], comp_id,
                "liteec.axis-%02d-max-acceleration", j) != 0) return -1;
        if (hal_param_bit_newf(HAL_RW, &params->axis_velocity_mode[j], comp_id,
                "liteec.axis-%02d-velocity-mode", j) != 0) return -1;
        if (hal_param_bit_newf(HAL_RW, &params->axis_invert[j], comp_id,
                "liteec.axis-%02d-invert", j) != 0) return -1;

        params->axis_scale[j]            = 1.0;
        params->axis_max_velocity[j]     = 1.0e9;
        params->axis_max_acceleration[j] = 1.0e9;
        params->axis_velocity_mode[j]    = 0;
        params->axis_invert[j]           = 0;
    }

    return 0;
}

static int liteec_create_io_pins(int comp_id,
                                 liteec_pins_t *pins,
                                 liteec_params_t *params)
{
    int j;

    for (j = 0; j < 32; j++) {
        if (hal_pin_bit_newf(HAL_OUT, &pins->gpio_in[j], comp_id,
                "liteec.gpio-in-%02d", j) != 0) return -1;
        if (hal_pin_bit_newf(HAL_IN, &pins->gpio_out[j], comp_id,
                "liteec.gpio-out-%02d", j) != 0) return -1;
        if (hal_param_bit_newf(HAL_RW, &params->gpio_invert_out[j], comp_id,
                "liteec.gpio-invert-out-%02d", j) != 0) return -1;
        params->gpio_invert_out[j] = 0;
    }

    if (hal_pin_bit_newf(HAL_IN, &pins->spindle_0_enable, comp_id,
            "liteec.spindle-0-enable") != 0) return -1;
    if (hal_pin_float_newf(HAL_IN, &pins->spindle_0_speed_cmd, comp_id,
            "liteec.spindle-0-speed-cmd") != 0) return -1;
    if (hal_pin_float_newf(HAL_OUT, &pins->spindle_0_speed_fb, comp_id,
            "liteec.spindle-0-speed-fb") != 0) return -1;
    if (hal_param_float_newf(HAL_RW, &params->spindle_0_scale, comp_id,
            "liteec.spindle-0-scale") != 0) return -1;
    params->spindle_0_scale = 1.0;

    if (hal_pin_bit_newf(HAL_OUT, &pins->connected, comp_id,
            "liteec.connected") != 0) return -1;
    if (hal_pin_u32_newf(HAL_OUT, &pins->op_state, comp_id,
            "liteec.op-state") != 0) return -1;
    if (hal_pin_u32_newf(HAL_OUT, &pins->wkc, comp_id,
            "liteec.wkc") != 0) return -1;
    if (hal_pin_bit_newf(HAL_OUT, &pins->error, comp_id,
            "liteec.error") != 0) return -1;
    if (hal_pin_u32_newf(HAL_OUT, &pins->cycle_count, comp_id,
            "liteec.cycle-count") != 0) return -1;

    if (hal_param_bit_newf(HAL_RW, &params->sim_loopback, comp_id,
            "liteec.sim-loopback") != 0) return -1;
    if (hal_param_bit_newf(HAL_RW, &params->sim_run, comp_id,
            "liteec.sim-run") != 0) return -1;
    if (hal_param_u32_newf(HAL_RW, &params->watchdog_timeout_ms, comp_id,
            "liteec.watchdog-timeout-ms") != 0) return -1;
    params->sim_loopback = 0;
    params->sim_run = 1;
    params->watchdog_timeout_ms = 15;

    return 0;
}

int main(int argc, char **argv)
{
    int comp_id;
    liteec_pins_t *pins;
    liteec_params_t *params;
    liteec_sim_t sim;
    liteec_rxpdo_t rx;
    liteec_txpdo_t tx;
    uint32_t cycle = 0;
    struct timespec ts;

    (void)argc;
    (void)argv;

    signal(SIGINT, liteec_signal_handler);
    signal(SIGTERM, liteec_signal_handler);

    comp_id = hal_init("liteec");
    if (comp_id < 0) {
        fprintf(stderr, "liteec_sim: hal_init basarisiz\n");
        return 1;
    }

    pins = (liteec_pins_t *)hal_malloc(sizeof(*pins));
    params = (liteec_params_t *)hal_malloc(sizeof(*params));
    if (!pins || !params) {
        fprintf(stderr, "liteec_sim: hal_malloc basarisiz\n");
        hal_exit(comp_id);
        return 1;
    }
    memset(pins, 0, sizeof(*pins));
    memset(params, 0, sizeof(*params));

    if (liteec_create_axis_pins(comp_id, pins, params) != 0 ||
        liteec_create_io_pins(comp_id, pins, params) != 0) {
        fprintf(stderr, "liteec_sim: pin olusturma basarisiz\n");
        hal_exit(comp_id);
        return 1;
    }

    liteec_sim_init(&sim, 0.001);
    memset(&rx, 0, sizeof(rx));
    memset(&tx, 0, sizeof(tx));

    hal_ready(comp_id);

    ts.tv_sec = 0;
    ts.tv_nsec = 1000000L; /* 1 ms */

    while (!g_done && params->sim_run) {
        int j;

        for (j = 0; j < LITEEC_NUM_AXES; j++) {
            double sign = params->axis_invert[j] ? -1.0 : 1.0;
            /* 2026-12-17 DUZELTME: mm -> count (axis_scale). Bkz. liteec.c */
            double sc = params->axis_scale[j];
            if (sc == 0.0) {
                sc = 1.0;
            }

            rx.axis[j].position_cmd =
                (int32_t)(*pins->axis_position_cmd[j] * sc * sign);
            rx.axis[j].velocity_cmd =
                (int32_t)(*pins->axis_velocity_cmd[j] * sc * sign);
            rx.axis[j].control = 0;
            if (*pins->axis_enable[j]) {
                rx.axis[j].control |= LITEEC_CTRL_ENABLE;
            }
            if (params->axis_velocity_mode[j]) {
                rx.axis[j].control |= LITEEC_CTRL_VELOCITY;
            }
            if (*pins->axis_index_enable[j]) {
                rx.axis[j].control |= LITEEC_CTRL_INDEX;
            }

            sim.max_velocity[j] =
                params->axis_max_velocity[j] * params->axis_scale[j];
            sim.max_acceleration[j] =
                params->axis_max_acceleration[j] * params->axis_scale[j];
        }

        rx.gpio_out = 0;
        for (j = 0; j < 32; j++) {
            int v = *pins->gpio_out[j] ? 1 : 0;
            if (params->gpio_invert_out[j]) {
                v = !v;
            }
            if (v) {
                rx.gpio_out |= (1u << j);
            }
        }

        rx.spindle_speed = (uint16_t)liteec_clampd(
            *pins->spindle_0_speed_cmd * params->spindle_0_scale,
            0.0, 10000.0);
        rx.spindle_control = *pins->spindle_0_enable ? 1u : 0u;
        rx.watchdog++;
        sim.loopback = params->sim_loopback ? 1 : 0;

        liteec_sim_update(&sim, &rx, &tx);

        for (j = 0; j < LITEEC_NUM_AXES; j++) {
            double sign = params->axis_invert[j] ? -1.0 : 1.0;
            /* 2026-12-17 DUZELTME: count -> mm (axis_scale'e bol) */
            double sc = params->axis_scale[j];
            if (sc == 0.0) {
                sc = 1.0;
            }

            *pins->axis_position_fb[j] =
                (double)tx.axis[j].position_fb * sign / sc;
            *pins->axis_velocity_fb[j] =
                (double)tx.axis[j].velocity_fb * sign / sc;
            *pins->axis_status[j] = (uint32_t)tx.axis[j].status;
        }

        for (j = 0; j < 32; j++) {
            *pins->gpio_in[j] = (tx.gpio_in >> j) & 1u;
        }

        *pins->spindle_0_speed_fb = (double)rx.spindle_speed;
        *pins->connected   = 1;
        *pins->op_state    = tx.status;
        *pins->wkc         = 1;
        *pins->error       = (tx.status & LITEEC_GSTAT_FAULT) ? 1 : 0;
        *pins->cycle_count = cycle++;

        nanosleep(&ts, NULL);
    }

    hal_exit(comp_id);
    return 0;
}
