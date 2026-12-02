from strategies.all_tes import *

# Будний набор стратегий
sim_bots_single_weekdays = {
    'LiteInvest:stockLI': {
        'AFLT': [
            (UTE9_TRACKER, (None, 22, 174, 5.5, 0.12, 175, 37, 200, 5), None),
            (PTE11_RAYMIYAMOTO, (None, None, 40, 38, 4.2, 4.7, 80, 171, 's', 'uo', 14, 200, 132, 86, 10, 43, 48, 39, 0, 9), None),
            (LTE2_FENNEC, (None, None, 29, 1.8, 15, 45, 25, 0.7, 1), None),
            (WTE8_MOUSE, (None, 9, 129, 44, 39, 177, 102, 179, 20, 40, 200, 0.29), None),
            (PTE17_AIUR, (None, None, 18, 15, 22, 138, 26, 0, 200, 0.3), None),
            (WTE3_BATYA, (None, 25, 108, 1.0, 0, 1, 1), None),
        ],
        'ALRS': [],
    },
}

sim_bots_pair_weekdays = {
    'LiteInvest:stockLI': [
        # ('TATN_TATNP', {'TATN': 1, 'TATNP': 1}, 5, (UTEP1_SPARTACUS, ('TATNP', 0.15, 0.02, 120, 10, 'close', False, 0, 18, 40), None)),
    ],
}

# Выходной набор стратегий
sim_bots_single_weekends = {
    'LiteInvest:stockLI': {
        'AFLT': [],
        'SBER': [],
    },
}

sim_bots_pair_weekends = {
    'LiteInvest:stockLI': [],
}

# Единый реестр профилей (подтягивается в UI и определяет имя файла БД: dbs/sim_<PC>_<PROFILE>.db)
sim_profiles = {
    'WEEKDAYS': {
        'single': sim_bots_single_weekdays,
        'pair': sim_bots_pair_weekdays,
    },
    'WEEKENDS': {
        'single': sim_bots_single_weekends,
        'pair': sim_bots_pair_weekends,
    },
}
