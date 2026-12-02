from strategies.all_tes import *

# Формат для одиночных стратегий:
# 'TICKER': [
#     (StrategyClass1, params_tuple1, mode1),
#     (StrategyClass2, params_tuple2, mode2),
# ]
sim_bots_single = {
    'LiteInvest:stockLI': {
        'AFLT': [
            (UTE9_TRACKER, (None, 22, 174, 5.5, 0.12, 175, 37, 200, 5), None),
        ],
        'ALRS': [
            (LTE2_FENNEC, (None, 22, 199, 2.7, 11, 43, 33, 0.7, 0), None),
        ],
        'SBER': [
            # Сюда можно добавить сразу пачку новых кандидатов после Optuna
        ],
    },
}

# Формат для парных стратегий:
# 'SLOT': [
#     ('PAIR_KEY', {'TICKER1': lot1, 'TICKER2': lot2}, tf, (PairStrategyClass, params_tuple, mode)),
# ]
sim_bots_pair = {
    'LiteInvest:stockLI': [
        # Пример:
        # ('TATN_TATNP', {'TATN': 1, 'TATNP': 1}, 5, (UTEP1_SPARTACUS, ('TATNP', 0.15, 0.02, 120, 10, 'close', False, 0, 18, 40), None)),
    ],
}
