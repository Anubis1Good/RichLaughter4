from strategies.BaseTE import BaseTE
from strategies.helpTEs.helpTE import TestTE, CloseAllTE, InspectorTE
from strategies.all_tes import *

# Формат записи:
# 'TICKER': (StrategyClass, params_tuple, mode)
bot_on_ticker = {
    'LiteInvest:stockLI': {
        # ------------WORK-----------
        # 06.12.26 -0.1
        'AFLT': (LTE2_FENNEC,(None,None,159,2.9,11,50,31,0.5,1,),None),
        # 30.11.26 +4.4 -7.4 +18.7 +5.3 -2.3
        'ALRS': (LTE2_FENNEC,(None,22,199,2.7,11,43,33,0.7,0,),None),
        # 30.11.26 +1 +0.2 -1 +2.6 -0.7
        'AQUA': (UTE9_ASTRAL,(None,19,13,7.4,0.17,),None),
        # 06.12.26 -7.7
        'ASTR': (LTE2_HOTS,(None,20,27,1.4,5,31,9,0,),None),
        # 30.11.26 +0.3 +3.6 +4 -8.3 -0.4
        'DATA': (LTE2_LYNX,(None,None,49,1.8,37,0.9,0,),None),
        # 30.11.26 +2 -4.1 +15.3 +7.3 -3.8
        'ENPG': (PTE14_RANGER,(None,24,30,35,52,8,10,92,),None),
        # 30.11.26 +6.4 -7.7 +1.9 -2
        'FESH': (LTE3a_LOTR,(None,None,86,5,32,200,),None),
        # 30.11.26
        # 'HYDR': (BaseTE, tuple(), None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 30.11.26 +0.2 +0.9 +4.9 -4.3 -22
        'IVAT': (STEML2_TUNNELER,(None,7,22,'std',2.3,0.179,),None),
        # 06.12.26 -5
        'MTLR': (PTE13_DUNE,(None,25,5,73,56,5,0.31,200,133,0.28,),None),
        # 30.11.26 -3.7 +2.8 +1.9
        'OZPH': (UTE9_POLITICIAN,(None,None,144,0.78,8,0.45,0,195,44,),None),
        # 30.11.26 -2.5 +5 +4.1 -2.4
        'RAGR': (PTE11_RAYMIYAMOTO,(None,24,22,46,1.6,4.5,89,178,'velcro','real_pedal',21,200,186,15,29,16,32,44,0,0,),None),
        # 06.12.26 -12.4
        'RNFT': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.78,55,3.0,11,120,31,0,),None),
        # 30.11.26
        # 'ROSN': (BaseTE, tuple(), None),
        # 06.12.26 -5.4
        'RUAL': (LTE2_FENNEC,(None,18,34,2.3,25,48,5,0.5,0,),None),
        # 30.11.26 -4.9 +10.4 -0.7 +3.8 +3.6
        'SFIN': (UTE6_SURVIVALIST,(None,None,114,132,2.8,1,6.1,5,6,0,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 06.12.26 -8
        'SNGSP': (STEML2_TUNNELER,(None,None,38,'std',1.1,0.401,),None),
        # 30.11.26 +2.2 +4.4 +14.6 -16.9
        'SPBE': (PTE17_AIUR,(None,9,137,67,75,55,35,1,200,0.4,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 30.11.26 -3.8 +4.3 +1.5 -4
        'VTBR': (PTE26_JUNKRAT,(None,None,86,41,14,5,49,0.5,),None),

    },
    'TradeSystem:stockTS': {
        # ------------WORK-----------
        # 06.12.26 +3.1
        'AFLT': (PTE14_RWDDCr,(None,None,8,30,183,134,200,),None),
        # 06.12.26 +0.3
        'ALRS': (PTE17_SELENDIS,(None,None,20,18,10,91,23,200,17,),None),
        # 30.11.26 +2.1 -5.1 -2.8 +3 +1.2
        'AQUA': (PTE17_ZEALOT,(None,31,18,10,18,152,32,200,),None),
        # 06.12.26 -4.1
        'ASTR': (LTE2_DRINKER,(None,13,91,2.1,130,46,35,0,),None),
        # 30.11.26 +1 +4.6 -3 +3.9 +0.7
        'DATA': (PTE11_ALICEMARASATO,(None,31,47,21,0.7,1.0,93,141,'real_wpedal','real_pedal',23,200,33,22,28,33,12,0,4,1,),None),
        # 30.11.26 +3.5 -6.9 +4 +10.4 -2.8
        'ENPG': (PTE17_SELENDIS,(None,None,10,9,129,142,21,200,21,),None),
        # 06.12.26 -2.6
        'FESH': (UTE6_SURVIVALIST,(None,55,22,34,2.2,1,4.7,100,5,0,),None),
        # 30.11.26
        # 'HYDR': (BaseTE, tuple(), None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 06.12.26 -22.9
        'IVAT': (PTE17_AIUR,(None,None,5,9,172,73,31,1,200,0.9,),None),
        # 06.12.26 -10.3
        'MTLR': (STEML3_RAPTOR,(None,33,'AFLT_raptor3_stocks_5m',0.63,55,3.0,25,194,94,0,),None),
        # 30.11.26 -1.6 +1.6 -7.1 +0.6 -2.9
        'OZPH': (UTE6_SURVIVALIST,(None,None,5,178,2.7,0,9.7,101,30,0,),None),
        # 30.11.26 нс нс +1.5 -7.6
        'RAGR': (PTE30_ETC2,(None,None,0,16,1,1,98,155,12,151,33,22,),None),
        # 30.11.26 +0.8 +9.2 -5.1 -13.7
        'RNFT': (PTE17_AIUR,(None,None,33,18,113,177,43,1,200,0.2,),None),
        # 30.11.26
        # 'ROSN': (BaseTE, tuple(), None),
        # 06.12.26 -5.6
        'RUAL': (PTE17_AIUR,(None,None,168,5,196,102,49,1,200,0.6,),None),
        # 30.11.26 -4.3 +9.4 +4.9 +2.3 +1.8
        'SFIN': (UTE9_POLITICIAN,(None,None,50,0.83,4,0.41,0,144,42,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 06.12.26 +1.7
        'SNGSP': (STEML3_RAPTOR,(None,None,'AFLT_raptor3_stocks_5m',0.71,55,3.0,98,68,52,0,),None),
        # 30.11.26 +3.4 -1.7 -13
        'SPBE': (WTE3_BATYA,(None,None,11,2.0,1,1,1,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 30.11.26 +2.9 +10.7 +5.8 -5.2
        'VTBR': (PTE4_U4,(None,54,19,44,76,200,'DC','real_pedal',16,0.38,),None),

    },
    # Второй счет (бывшие AFLT2, ALRS2 и т.д.):
    'LiteInvest:stockLI_2': {
        # 'APTK': (InspectorTE, tuple(), None),
        # 'SBER': (InspectorTE, tuple(), None),
        # 'AFLT': (PTE2_DDCrWork_level_test, (None, None, 40), None),
    },
}


def init_trader(slot: str, ticker: str):
    slot_cfg = bot_on_ticker.get(slot, {})
    if ticker in slot_cfg:
        return slot_cfg[ticker]
    return (BaseTE, tuple(), None)
