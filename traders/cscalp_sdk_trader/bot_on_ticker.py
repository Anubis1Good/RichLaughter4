from strategies.BaseTE import BaseTE
from strategies.helpTEs.helpTE import TestTE, CloseAllTE, InspectorTE
from strategies.all_tes import *

# Словарь профилей для боевого трейдера CScalp SDK:
# Формат записи внутри слота: 'TICKER': (StrategyClass, params_tuple, mode)
cs_profiles = {
    'WEEKDAYS': {
        'LiteInvest:stockLI': {
            # ------------WORK-----------
            # 08.12.26 -5.6 +7.7
            'AFLT': (STEML6_SOFTLOCK, (None, None, 'softlock_stocks_catboost_071226', 0.63, 55, 3.0, 0, 179, 163, 51, 105, 35, 60, 58, 41, 80, 2.65,), None),
            # 07.12.26 -1.7 +3.9
            'ALRS': (UTE6_SURVIVALIST, (None, None, 8, 16, 2.2, 1, 1.4, 57, 39, 0,), None),
            # 08.12.26 нс +3.1
            'AQUA': (PTE30_ETC, (None, None, 1, 15, 1, 1, 51, 113, 92, 37, 76, 34,), None),
            # 07.12.26 +12.2 +18.8
            'DATA': (STEML3_RAPTOR, (None, None, '0512_raptor3_stocks_5m', 0.65, 55, 3.0, 14, 184, 57, 0,), None),
            # 11.12.26 +0.9
            'ENPG': (UTE9_ASTRAL, (None, 40, 11, 1.4, 0.12,), None),
            # 07.12.26 +11.1 -19.3
            'FESH': (STEML3_RAPTOR, (None, None, 'AFLT_raptor3_stocks_5m', 0.68, 55, 3.0, 9, 14, 44, 0,), None),
            # 07.12.26 +1.8 -3.3
            'HYDR': (LTE2_FENNEC, (None, None, 127, 2.1, 12, 36, 6, 1.4, 1,), None),
            # 11.12.26 +2.1
            'IRAO': (LTE1_IGOGOSHA2, (None, None, 94, 16, '%d', 24, 0.38, 11, 200,), None),
            # 11.12.26 +0
            'RAGR': (STEML6_SOFTLOCK, (None, None, 'softlock_stocks_lgbm_071226', 0.61, 55, 3.0, 0, 91, 33, 83, 97, 6, 114, 82, 39, 92, 2.7,), None),
            # 11.12.26 -5.1
            'RNFT': (PTE14_RWDDCr, (None, None, 10, 37, 97, 48, 200,), None),
            # 11.12.26 +1.6
            'ROSN': (PTE11_RAYMIYAMOTO, (None, 25, 50, 24, 0.9, 0.8, 49, 178, 'uo', 'uo', 5, 200, 117, 83, 46, 50, 8, 11, 0, 18,), None),
            # 11.12.26 +2.2
            'RUAL': (WTE8_MOUSE, (None, 30, 74, 20, 34, 12, 158, 174, 7, 73, 200, 0.4,), None),
            # 30.11.26 -4.9 +10.4 -0.7 +3.8 +3.6 +4.2 -3.7
            'SFIN': (UTE6_SURVIVALIST, (None, None, 114, 132, 2.8, 1, 6.1, 5, 6, 0,), None),
            # 07.12.26 +2.6 +3.3
            'SNGSP': (PTE17_ALDERA, (None, None, 13, 10, 29, 19, 19, 200, 106, 35,), None),
            # 11.12.26 -10.7
            'SPBE': (LTE1_PIN, (None, None, 5, 12, 35, 5,), None),
            # 11.12.26 -1.9
            'T': (UTE9_POLITICIAN, (None, None, 85, 0.44, 10, 0.14, 0, 49, 24,), None),
            # 07.12.26 -8.5 +20.2
            # 'VKCO': (PTE17_SELENDIS, (None, None, 11, 5, 42, 194, 8, 200, 139,), None),
            # 30.11.26 -3.8 +4.3 +1.5 -4 -5.1 +3.1
            'VTBR': (PTE26_JUNKRAT, (None, None, 86, 41, 14, 5, 49, 0.5,), None),
        },
        'TradeSystem:stockTS': {
            # ------------WORK-----------
            # 11.12.26 +3.8
            'AFLT': (LTE2_LYNX, (None, 22, 152, 0.9, 121, 1.4, 0,), None),
            # 08.12.26 +11.2 +2.1
            'ALRS': (LTE1_PIN, (None, 12, 9, 6, 42, 3,), None),
            # 11.12.26 -1
            'AQUA': (PTE11_RAYMIYAMOTO, (None, 30, 32, 17, 2.8, 3.3, 146, 190, 'wpedal', 'pedal', 9, 200, 19, 81, 2, 9, 34, 11, 0, 13,), None),
            # 30.11.26 +1 +4.6 -3 +3.9 +0.7 +21.8 -3
            'DATA': (PTE11_ALICEMARASATO, (None, 31, 47, 21, 0.7, 1.0, 93, 141, 'real_wpedal', 'real_pedal', 23, 200, 33, 22, 28, 33, 12, 0, 4, 1,), None),
            # 11.12.26 +1
            'ENPG': (PTE14_RANGER, (None, 24, 30, 35, 52, 8, 10, 92,), None),
            # 06.12.26 -2.6 +8.9 -3.6
            'FESH': (UTE6_SURVIVALIST, (None, 55, 22, 34, 2.2, 1, 4.7, 100, 5, 0,), None),
            # 11.12.26 +7.7
            'HYDR': (PTE17_PHOENIX, (None, 24, 70, 22, 179, 118, 34, 0, 200,), None),
            # 11.12.26 +2.5
            'IRAO': (PTE14_RENEGADE, (None, None, 8, 49, 138, 24, 13, 65,), None),
            # 11.12.26 +5.1
            'RAGR': (PTE11_RAYMIYAMOTO, (None, 24, 22, 46, 1.6, 4.5, 89, 178, 'velcro', 'real_pedal', 21, 200, 186, 15, 29, 16, 32, 44, 0, 0,), None),
            # 07.12.26 +2 -6.4
            'RNFT': (LTE2_HOTS, (None, None, 170, 3.0, 10, 37, 20, 0,), None),
            # 08.12.26 -1 -1.2
            'ROSN': (PTE17_ZEALOT, (None, 51, 19, 5, 158, 145, 22, 200,), None),
            # 11.12.26 +3.7
            'RUAL': (LTE3a_LOTR, (None, 29, 179, 31, 31, 200,), None),
            # 30.11.26 -4.3 +9.4 +4.9 +2.3 +1.8 +3 -7.8
            'SFIN': (UTE9_POLITICIAN, (None, None, 50, 0.83, 4, 0.41, 0, 144, 42,), None),
            # 11.12.26 +2.8
            'SNGSP': (PTE26_JUNKRAT, (None, None, 104, 28, 45, 22, 165, 0.35,), None),
            # 11.12.26 +8.1
            'SPBE': (UTE9_GRAVY2, (None, None, 54, 0.37, 10, 0.34, 0.35, 0,), None),
            # 11.12.26 +4.6
            'T': (WTE4_DOG, (None, 120, 92, 49,), None),
            # 11.12.26 +11.3
            # 'VKCO': (PTE17_AIUR, (None, None, 194, 121, 112, 9, 32, 1, 200, 0.3,), None),
        },
    },

    'WEEKENDS': {
        'LiteInvest:stockLI': {
            # 13.12.26 +0.1
            'AFLT': (LTE1_PIN,(None,20,185,7,49,3,),None),
            # 13.12.26 +0.3
            'ALRS': (LTE1_IGOGOSHA2,(5,None,136,197,'cmo',10,0.09,30,200,),None),
            # 13.12.26 +0.3
            'AQUA': (WTE3_BATYA,(None,17,51,0.5,1,1,1,),None),
            # 13.12.26 +0.8
            'ASTR': (PTE14_RENEGADE,(None,None,67,22,8,5,16,58,),None),
            # 13.12.26 +2.8
            'DATA': (PTE11_RAYMIYAMOTO,(21,None,57,156,0.5,4.0,24,179,'uo','s',19,200,58,24,23,22,9,42,0,13,),None),
            # 13.12.26 -0.1
            'ENPG': (LTE2_LYNX,(None,None,55,3.0,16,0.9,0,),None),
            # 13.12.26 +4.1
            'FESH': (STEML2_TUNNELER,(None,56,112,'std',0.1,0.025,),None),
            # 13.12.26 -3
            'HYDR': (UTE9_POLITICIAN,(23,None,173,0.84,8,0.48,0,18,12,),None),
            # 13.12.26 нс
            'IRAO': (UTE6_SURVIVALIST,(26,35,126,176,1.0,0,6.5,187,26,0,),None),
            # 13.12.26 +0.7
            'IVAT': (LTE2_DRG,(None,2,33,1.4,5,35,26,0,),None),
            # 13.12.26 -1.2
            'MAGN': (UTE6_SURVIVALIST,(None,None,26,148,2.1,1,5.9,126,11,0,),None),
            # 13.12.26 -0.1
            'MTLR': (UTE9_ASTRAL,(None,None,61,7.1,0.12,),None),
            # 13.12.26 +0.2
            'OGKB': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.56,55,3.0,104,49,92,0,),None),
            # 13.12.26 -1
            'OZPH': (LTE3a_LOTR,(None,None,94,11,29,200,),None),
            # 13.12.26 +0.4
            'RAGR': (PTE17_SELENDIS,(17,None,13,5,68,163,26,200,101,),None),
            # 13.12.26 -2.2
            'RNFT': (UTE6_SURVIVALIST,(None,None,69,50,1.7,1,9.4,156,40,0,),None),
            # 13.12.26 -1.2
            'ROSN': (LTE2_LYNX,(None,None,34,1.4,38,1.0,0,),None),
            # 13.12.26 -2.5
            'RTKM': (WTE3_BATYA,(None,None,75,2.0,1,1,1,),None),
            # 13.12.26 -1
            'SBER': (PTE17_ALDERA,(None,229,37,18,188,190,1,200,99,5,),None),
            # 13.12.26 -1.2
            'SBERP': (LTE1_PIN,(None,266,38,15,50,3,),None),
            # 13.12.26 -1.8
            'SELG': (PTE4_U4,(None,None,37,78,174,200,'VC','pedal',3,0.35,),None),
            # 13.12.26 -0.5
            'SIBN': (PTE14_RWDDCr,(None,96,12,45,107,59,200,),None),
            # 13.12.26 -0.7
            'SNGSP': (PTE4_U4,(None,None,64,77,29,200,'WC','rsi',2,0.44,),None),
            # 13.12.26 +1.7
            'TATN': (LTE1_IGOGOSHA2,(None,None,161,40,'rsi',12,0.1,36,200,),None),
            # 13.12.26 +0.5
            'TATNP': (PTE17_ALDERA,(None,42,42,14,149,100,1,200,92,24,),None),
            # 13.12.26 +6.5
            'VKCO': (UTE9_TRACKER,(17,32,5,9.5,0.14,178,54,200,28,),None),
            # 13.12.26 +0.9
            'VTBR': (WTE3_BATYA,(34,None,74,1.9,1,1,1,),None),
        },
        'TradeSystem:stockTS': {
            # 13.12.26 -0
            'AFLT': (LTE1_IGOGOSHA2,(None,None,187,51,'mfi',20,0.01,55,200,),None),
            # 13.12.26 нс
            'ALRS': (PTE26_JUNKRAT,(None,17,71,20,31,16,32,0.55,),None),
            # 13.12.26 +0.5
            'AQUA': (UTE9_GRAVY2,(12,None,53,0.98,12,0.45,0.85,0,),None),
            # 13.12.26 +1.1
            'ASTR': (WTE3_BATYA,(None,39,47,1.2,0,1,1,),None),
            # 13.12.26 -0.4
            'DATA': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.55,55,3.0,94,55,75,0,),None),
            # 13.12.26 -0.4
            'ENPG': (LTE3a_LOTR,(30,51,19,23,28,200,),None),
            # 13.12.26 -2.4
            'FESH': (UTE6_SURVIVALIST,(23,None,112,18,2.6,0,5.5,99,9,0,),None),
            # 13.12.26 -3
            'HYDR': (PTE11_SAYATAKAGI,(22,None,51,23,3.3,0.8,137,70,'mfi','s',5,200,41,21,45,48,14,0,4,),None),
            # 13.12.26 -1.2
            'IRAO': (UTE9_GRAVY2,(None,None,152,0.54,6,0.46,0.85,0,),None),
            # 13.12.26 нс
            'IVAT': (LTE2_HOTS,(None,None,44,1.1,5,43,37,1,),None),
            # 13.12.26 -1.2
            'MAGN': (UTE9_POLITICIAN,(None,21,91,0.51,8,0.22,0,31,10,),None),
            # 13.12.26 +0.1
            'MTLR': (PTE17_SELENDIS,(None,None,9,29,12,158,12,200,69,),None),
            # 13.12.26 -1.1
            'OGKB': (STEML2_TUNNELER,(None,None,15,'std',1.3,0.42,),None),
            # 13.12.26 +0.4
            'OZPH': (PTE11_ALICEMARASATO,(None,None,40,119,1.2,1.1,60,71,'mfi','real_wpedal',3,200,22,57,5,2,35,0,5,1,),None),
            # 13.12.26 -1.5
            'RAGR': (UTE6_SURVIVALIST,(11,None,20,22,2.9,1,9.1,190,25,0,),None),
            # 13.12.26 -2.8
            'RNFT': (PTE11_ALICEMARASATO,(6,None,26,67,0.5,2.3,7,142,'velcro','rsi',22,200,58,38,22,14,1,0,11,0,),None),
            # 13.12.26 +0.1
            'ROSN': (PTE17_AIUR,(None,None,56,7,151,191,3,1,200,0.0,),None),
            # 13.12.26 -1.4
            'RTKM': (WTE7_PARADOX2,(None,25,12,1.5,51,0.6,),None),
            # 13.12.26 -1.3
            'SBER': (PTE4_U4,(None,None,165,33,48,200,'VC','wpedal',25,0.12,),None),
            # 13.12.26 -1.2
            'SBERP': (PTE11_SHIZUKAMARIKAWA,(None,289,19,55,4.4,0.7,49,27,'velcro','mfi',2,200,68,16,43,19,10,0,14,1,),None),
            # 13.12.26 -0.7
            'SELG': (UTE9_GRAVY2,(15,None,104,0.1,4,0.47,2.0,1,),None),
            # 13.12.26 +0.5
            'SIBN': (UTE6_SURVIVALIST,(None,None,151,167,2.7,0,5.3,115,25,0,),None),
            # 13.12.26 -0.7
            'SNGSP': (UTE9_POLITICIAN,(None,None,59,0.31,12,0.05,0,82,16,),None),
            # 13.12.26 -1.1
            'TATN': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.74,55,3.0,96,169,8,0,),None),
            # 13.12.26 -0.2
            'TATNP': (PTE14_RENEGADE,(None,53,31,30,196,11,7,90,),None),
            # 13.12.26 -2.3
            'VKCO': (PTE4_U4,(None,None,44,33,115,200,'VC','pedal',18,0.24,),None),
            # 13.12.26 +0.5
            'VTBR': (PTE17_SELENDIS,(None,None,65,5,159,151,32,200,152,),None),
        },
    },
    'CassTest': {
        'Cassandra:stock': {
            # 27.12.2026 
            'APTK': (LTE5a_MORIA, (None, None, 1, 4, 0.13, 0.80, 12, 40, 0.25, 3.5, 80, 12, 2, 0), None),
            # 27.12.2026 -6.2
            # 'ELFV': (STEML2_TUNNELER,(None,None,78,'std',0.2,0.319,),None),
            # 27.12.2026 +0
            'ENPG': (PTE17_SELENDIS,(None,None,10,9,129,142,21,200,21,),None),
            # 25.12.2026 +0.2
            # 'FIXR': (PTE26_JUNKRAT,(None,None,189,31,34,8,25,0.45,),None),
            # 27.12.2026 
            # 'LSNGP': (LTE6a_KHAZADDUM, (None, None, 1, 6, 0.10, 0.65, 12, 40, 0.25, 3.0, 20, 14, 3, 1, 10.0, 1), None),
            # 27.12.2026 
            # 'MSRS': (LTE5d_GANDALF, (None, 12, 1, 0.88, 1.5, 0.30, 20, 1.8, 0.40, 0), None),
            # 27.12.2026 -6.5
            'RAGR': (UTE9_POLITICIAN,(None,24,118,0.5,10,0.1,0,123,19,),None),
            # 27.12.2026 
            # 'RENI': (PTE17_PHOENIX,(None,None,12,10,176,74,12,1,200,),None),
            # 25.12.2026 +4.7 -4.2
            'RTKM': (PTE11_ALICEMARASATO,(None,30,20,191,1.3,4.0,35,129,
            'velcro','real_pedal',16,200,179,17,7,11,20,0,10,0,),None),
            # 25.12.2026 -1
            'SFIN': (UTE6_SURVIVALIST,(None,None,114,21,1.7,0,7.7,14,43,0,),None),
        },
    },
    'FUTURES': {
        'LiteInvest:fortsLI': {
            # 'CNYRUBF': (StrategyClass, params_tuple, mode),
        },
        'TradeSystem:fortsTS': {},
    },

}

# Для обратной совместимости
bot_on_ticker = cs_profiles['WEEKDAYS']


def init_trader(slot: str, ticker: str, profile: str = 'WEEKDAYS'):
    profile_cfg = cs_profiles.get(profile, {})
    slot_cfg = profile_cfg.get(slot, {})
    if ticker in slot_cfg:
        return slot_cfg[ticker]
    return (BaseTE, tuple(), None)
