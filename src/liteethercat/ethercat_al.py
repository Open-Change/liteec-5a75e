#!/usr/bin/env python3
"""
AL State Machine ESC icin — SOES (OpenEtherCATsociety) referansina uygun.

Referans: https://github.com/OpenEtherCATsociety/SOES  (soes/esc.c, soes/esc.h)

Desteklenen durumlar ve gecisler (ETG.1000.4 / ETG.1000.6):
  INIT   (0x01) -> PREOP  (0x02) : SM0/SM1 yapilandirilmis + aktif olmali
  PREOP  (0x02) -> SAFEOP (0x04) : SM2/SM3 yapilandirilmis olmali
  SAFEOP (0x04) -> OP     (0x08) : SM2/SM3 aktif olmali (outputs enable)
  Herhangi bir durum -> INIT     : her zaman serbest
  OP -> SAFEOP / PREOP           : serbest (outputs disable)

Hata durumunda AL Status'a ERROR (0x10) biti eklenir ve AL Status Code
(0x0134) SOES ile ayni kodlarla yazilir.

SOES'ten alinan sabitler:
  AL_STATEMASK      = 0x001f
  AL_ERRACKMASK     = 0x000f
  ALERR_NONE        = 0x0000
  ALERR_INVALIDSTATECHANGE = 0x0011
  ALERR_UNKNOWNSTATE       = 0x0012
  ALERR_INVALIDMBXCONFIG   = 0x0016
  ALERR_INVALIDSMCONFIG    = 0x0017
  ALERR_INVALIDOUTPUTSM    = 0x001d
  ALERR_INVALIDINPUTSM     = 0x001e
"""

from migen import *


class ALStateMachine(Module):
    # AL durumlari (SOES: ESCinit/ESCpreop/ESCsafeop/ESCop/ESCerror)
    AL_STATE_INIT   = 0x01
    AL_STATE_PREOP  = 0x02
    AL_STATE_SAFEOP = 0x04
    AL_STATE_OP     = 0x08
    AL_STATE_ERROR  = 0x10

    # AL Status Code (SOES esc.h ALERR_*)
    ALERR_NONE               = 0x0000
    ALERR_UNSPECIFIEDERROR   = 0x0001
    ALERR_INVALIDSTATECHANGE = 0x0011
    ALERR_UNKNOWNSTATE       = 0x0012
    ALERR_INVALIDMBXCONFIG   = 0x0016
    ALERR_INVALIDSMCONFIG    = 0x0017
    ALERR_INVALIDOUTPUTSM    = 0x001D
    ALERR_INVALIDINPUTSM     = 0x001E

    # Maskeler (SOES esc.h)
    AL_STATEMASK  = 0x001F
    AL_ERRACKMASK = 0x000F

    def __init__(self):
        # ESC register arayuzu
        self.al_control       = Signal(16)          # 0x0120-0x0121
        self.al_status        = Signal(16, reset=self.AL_STATE_INIT)  # 0x0130
        self.al_status_code   = Signal(16, reset=self.ALERR_NONE)     # 0x0134

        # Master AL Control yazdi (tek cevrimlik strobe)
        self.al_control_write = Signal()
        self.al_control_value = Signal(16)

        # SM yapilandirma durumu (SM manager'dan gelir)
        self.sm0_configured = Signal()
        self.sm1_configured = Signal()
        self.sm2_configured = Signal()
        self.sm3_configured = Signal()

        # Master SM activate register'ini yazdiysa 1
        self.sm0_activated = Signal()
        self.sm1_activated = Signal()
        self.sm2_activated = Signal()
        self.sm3_activated = Signal()

        # Cikislar (SM manager'a)
        self.inputs_enable  = Signal()
        self.outputs_enable = Signal()

        # Teshis
        self.state_changes_ok  = Signal(32)
        self.state_changes_err = Signal(32)

        # Dahili durum
        current_state = Signal(4, reset=self.AL_STATE_INIT)
        requested     = Signal(4)
        error_ack     = Signal()

        self.comb += [
            requested.eq(self.al_control_value[0:4]),
            error_ack.eq(self.al_control_value[4]),
        ]

        # ------------------------------------------------------------------
        # Ana state machine (tek cevrim, al_control_write strobe'unda)
        # ------------------------------------------------------------------
        self.sync += [
            If(self.al_control_write,
                Case(requested, {
                    # INIT: her zaman serbest
                    self.AL_STATE_INIT: [
                        current_state.eq(self.AL_STATE_INIT),
                        self.al_status.eq(self.AL_STATE_INIT),
                        self.al_status_code.eq(self.ALERR_NONE),
                        self.inputs_enable.eq(0),
                        self.outputs_enable.eq(0),
                        self.state_changes_ok.eq(self.state_changes_ok + 1),
                    ],

                    # PREOP: INIT'ten SM0/SM1 dogrulamasi ile
                    self.AL_STATE_PREOP: [
                        If((current_state == self.AL_STATE_INIT) |
                           (current_state == self.AL_STATE_PREOP),
                            If(self.sm0_configured & self.sm1_configured &
                               self.sm0_activated & self.sm1_activated,
                                current_state.eq(self.AL_STATE_PREOP),
                                self.al_status.eq(self.AL_STATE_PREOP),
                                self.al_status_code.eq(self.ALERR_NONE),
                                self.state_changes_ok.eq(
                                    self.state_changes_ok + 1),
                            ).Else(
                                # SOES: ALERR_INVALIDMBXCONFIG (0x0016)
                                self.al_status.eq(self.AL_STATE_INIT |
                                                  self.AL_STATE_ERROR),
                                self.al_status_code.eq(
                                    self.ALERR_INVALIDMBXCONFIG),
                                self.state_changes_err.eq(
                                    self.state_changes_err + 1),
                            )
                        ).Else(
                            # SAFEOP/OP -> PREOP: outputs kapat
                            current_state.eq(self.AL_STATE_PREOP),
                            self.al_status.eq(self.AL_STATE_PREOP),
                            self.al_status_code.eq(self.ALERR_NONE),
                            self.outputs_enable.eq(0),
                            self.state_changes_ok.eq(
                                self.state_changes_ok + 1),
                        )
                    ],

                    # SAFEOP: PREOP'tan SM2/SM3 dogrulamasi ile
                    self.AL_STATE_SAFEOP: [
                        If(current_state == self.AL_STATE_PREOP,
                            If(self.sm2_configured & self.sm3_configured,
                                current_state.eq(self.AL_STATE_SAFEOP),
                                self.al_status.eq(self.AL_STATE_SAFEOP),
                                self.al_status_code.eq(self.ALERR_NONE),
                                self.inputs_enable.eq(1),
                                self.state_changes_ok.eq(
                                    self.state_changes_ok + 1),
                            ).Else(
                                # SOES: ALERR_INVALIDOUTPUTSM (0x001d)
                                self.al_status.eq(self.AL_STATE_PREOP |
                                                  self.AL_STATE_ERROR),
                                self.al_status_code.eq(
                                    self.ALERR_INVALIDOUTPUTSM),
                                self.state_changes_err.eq(
                                    self.state_changes_err + 1),
                            )
                        ).Elif(current_state == self.AL_STATE_SAFEOP,
                            self.al_status.eq(self.AL_STATE_SAFEOP),
                            self.al_status_code.eq(self.ALERR_NONE),
                            self.state_changes_ok.eq(
                                self.state_changes_ok + 1),
                        ).Elif(current_state == self.AL_STATE_OP,
                            # OP -> SAFEOP: outputs kapat
                            current_state.eq(self.AL_STATE_SAFEOP),
                            self.al_status.eq(self.AL_STATE_SAFEOP),
                            self.al_status_code.eq(self.ALERR_NONE),
                            self.outputs_enable.eq(0),
                            self.state_changes_ok.eq(
                                self.state_changes_ok + 1),
                        ).Else(
                            # INIT -> SAFEOP: gecersiz
                            self.al_status.eq(self.AL_STATE_INIT |
                                              self.AL_STATE_ERROR),
                            self.al_status_code.eq(
                                self.ALERR_INVALIDSTATECHANGE),
                            self.state_changes_err.eq(
                                self.state_changes_err + 1),
                        )
                    ],

                    # OP: SAFEOP'tan SM2/SM3 aktif ise
                    self.AL_STATE_OP: [
                        If(current_state == self.AL_STATE_SAFEOP,
                            If(self.sm2_activated & self.sm3_activated,
                                current_state.eq(self.AL_STATE_OP),
                                self.al_status.eq(self.AL_STATE_OP),
                                self.al_status_code.eq(self.ALERR_NONE),
                                self.outputs_enable.eq(1),
                                self.state_changes_ok.eq(
                                    self.state_changes_ok + 1),
                            ).Else(
                                # SOES: ALERR_INVALIDINPUTSM (0x001e)
                                self.al_status.eq(self.AL_STATE_SAFEOP |
                                                  self.AL_STATE_ERROR),
                                self.al_status_code.eq(
                                    self.ALERR_INVALIDINPUTSM),
                                self.state_changes_err.eq(
                                    self.state_changes_err + 1),
                            )
                        ).Elif(current_state == self.AL_STATE_OP,
                            # OP -> OP: OK
                            self.al_status.eq(self.AL_STATE_OP),
                            self.al_status_code.eq(self.ALERR_NONE),
                            self.state_changes_ok.eq(
                                self.state_changes_ok + 1),
                        ).Else(
                            # INIT/PREOP -> OP: gecersiz
                            self.al_status.eq(current_state |
                                              self.AL_STATE_ERROR),
                            self.al_status_code.eq(
                                self.ALERR_INVALIDSTATECHANGE),
                            self.state_changes_err.eq(
                                self.state_changes_err + 1),
                        )
                    ],

                    # Bilinmeyen durum
                    "default": [
                        self.al_status.eq(current_state | self.AL_STATE_ERROR),
                        self.al_status_code.eq(self.ALERR_UNKNOWNSTATE),
                        self.state_changes_err.eq(
                            self.state_changes_err + 1),
                    ],
                })
            )
        ]

        # ------------------------------------------------------------------
        # Hata onaylama (SOES: AL Control bit 4 = Error ACK)
        # ------------------------------------------------------------------
        self.sync += [
            If(self.al_control_write & error_ack & self.al_status[4],
                self.al_status[4].eq(0),
                self.al_status_code.eq(self.ALERR_NONE),
            )
        ]
