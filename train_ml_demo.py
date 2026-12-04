# from ml_engine.ModelTrainer import ModelTrainer
# from strategies.STEs.STE_ML10_19 import STEML3_RAPTOR
# from testing.CheckTETrader import CheckTETrader
# from testing.test_constants import MAIN_FEE, DAYS_MODE, SLIP_STOP_DELTA

# if __name__ == '__main__':
#     # 1. Создаём шаблон робота с нужными параметрами индикаторов
#     robot_template = STEML3_RAPTOR(
#         period=55,
#         n_std=3.0,
#         period_dc=30,
#         period_rsi=30,
#         period_adx=30,
#         mode_ideal=0,
#     )

#     # 2. Обучаем модель на длинной истории (можно передать 1 файл или маску всех акций!)
#     trainer = ModelTrainer(val_ratio=0.2, embargo_bars=60)
#     trainer.train_for_robot(
#         robot=robot_template,
#         data_sources=r'_data_for_tests\\for_ml_train\*.parquet',
#         save_name='raptor3_stocks_5m',
#         algo='hgb',
#     )

#     # 3. Проверяем готового предобученного робота на конкретной бумаге
#     trader = CheckTETrader(
#         df=r'_data_for_tests\data_stock_5m\AFLT_5_1796384344.parquet',
#         ws=None,
#         fee=MAIN_FEE,
#         symbol='AFLT',
#         days_mode=DAYS_MODE,
#         slip_stop_delta=SLIP_STOP_DELTA,
#     )

#     bot = STEML3_RAPTOR(
#         symbol=trader.symbol,
#         price_step=trader.price_step,
#         stop=None,
#         take=None,
#         model_name='raptor3_stocks_5m',
#         prob_threshold=0.58,
#     )
#     trader.ws = bot
#     trader.check_strategy_faster()
#     print(trader.get_statistics())


from ml_engine.ModelTrainer import ModelTrainer
from strategies.STEs.STE_ML10_19 import STEML4_SMCVSA

if __name__ == '__main__':
    robot_template = STEML4_SMCVSA(
        period_vsa=20,
        period_smc=40,
        horizon=16,
        tp_pct=0.006,   # +0.6% тейк-барьер
        sl_pct=0.003,   # -0.3% стоп-барьер
    )
    trainer = ModelTrainer(val_ratio=0.2, embargo_bars=30)
    trainer.train_for_robot(
        robot=robot_template,
        data_sources=r'_data_for_tests\\for_ml_train\*.parquet',
        save_name='smc_vsa_5m',
        algo='lgbm',  # или 'hgb' / 'catboost'
    )

