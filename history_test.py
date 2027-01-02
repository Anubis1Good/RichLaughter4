import matplotlib.pyplot as plt
from testing.CheckTETrader import CheckTETrader
from strategies.all_tes import *
from strategies.helpTEs.debugTE import DebugAction,DebugMean
from testing.test_constants import *


# PATH_DF = '_data_for_tests\data_stock_5m\AFLT_5_1796491052.parquet'
symbol = PATH_DF.split('\\')[-1].split('_')[0]
# fee = 0.001
# window = 60
# window = 110
# window = 200
# ws = [EG,[]]
# ws = [EG,(100,30,20)]
# ws = [UEG4_FALCON,],

# ws = (PEG30_ETC,(None,None,1,5,1,1,11,6,37,15,14,65),1,None)
ws = (STEML6_SOFTLOCK,(None,None,'softlock_stocks_catboost_071226',0.63,55,3.0,0,179,163,51,105,35,60,58,41,80,2.65,),None)
# ws = (UEG7_LOVERDUCK,[])
# ws = (DebugMean,[])
cegt = CheckTETrader(
    PATH_DF,
    ws,
    MAIN_FEE,
    symbol,
    measure_time=True,
    use_tqdm=True,
    window=WINDOW,
    days_mode=DAYS_MODE, #заменить на DAYS_MODE, если надо сравнить с оптимизацией
    slip_stop_delta=SLIP_STOP_DELTA
)
# cegt.df = cegt.df.iloc[-500:]
# cegt.check_strategy_fast()
# cegt.print_statistics()
cegt.check_strategy_faster()
# cegt.check_strategy_faster(debug=True)
# cegt.check_strategy_window2()
# cegt.ws.save_to_csv("faster_actions.csv")
# cegt.ws.save_to_csv("faster_means.csv")
cegt.print_statistics()
# cegt.plot_chart_and_sequtity()
# ef_fast = cegt.trade_data['step_eq_fee']

cegt.plot_chart_and_sequtity()
# cegt.ws.debug_data = []
# cegt.check_strategy_window()
# cegt.print_statistics()
# cegt.plot_chart_and_sequtity()
# ef_window = cegt.trade_data['step_eq_fee']
# eqf = cegt.trade_data['equity_fee']
# print(eqf)
# cegt.ws.save_to_csv("window_actions.csv")
# cegt.ws.save_to_csv("window_means.csv")
# cegt.check_strategy_fast_debug()
# result_row = cegt.get_statistics()
# print(result_row)

# cegt.process_old_type_result()
# full_name_img = os.path.join(images_folder, f"{name_file}.png")
# name_bot = 'Vasya'
# plt.figure(figsize=(12, 6))
# plt.plot(eqf, color='red', label='Equity')
# # plt.plot(ef_window, color='red', label='Equity')
# # plt.plot(ef_fast, color='blue', label='Equity with Fees')
# plt.show()
# plt.title(f"{name_bot}")
# plt.legend()
# plt.savefig(full_name_img, bbox_inches='tight')
# plt.close()