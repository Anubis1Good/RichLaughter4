from time import time
from datetime import date,timedelta

from loaders.ApiMoexLoader import ApiMoexLoader
from datetime import date,timedelta
# # start_date = '2025-02-01'

today = date.today()
start_date = str(today - timedelta(days=20))
end_date = None

# start_date = str(today - timedelta(days=300))
# end_date = str(today - timedelta(days=30))

fut = False
fut = True
if fut:
    tickers = (
        'BMG7','GNH7',
        'CNYRUBF','CRH7',
        'GAZPF','GZH7',
        'GLDRUBF','GLH7',
        'SLVRUBF','S1H7',
        'IMOEXF','MMH7',
        'BTCUSDF','NAH7',
        )
    folder_save = '_data_for_tests\data_fut_1m'
else:
    tickers = (
        'SBER','VTBR','T','ROSN','NLMK','CHMF',
        'TATN','SNGSP','SIBN','MTLR','MAGN','ALRS',
        'SBERP','TATNP','AFLT','FEES','RUAL','VKCO',
        'ENPG','IRAO','SFIN','RAGR','SPBE','ASTR',

        'AQUA','DATA','FESH','HYDR','IVAT','LSRG',
        'OGKB','OZPH','RNFT','RTKM','RTKMP','SELG',

        'APTK','DELI','ELFV','ETLN','FIXR','LSNGP',
        'MRKC','MRKP','MRKV','MRKZ','MSNG','MSRS',
        'PRMD','SOFL','TGKA','FLOT','RENI','TRMK',
        )
    # tickers = (
    #     'OGKB','ETLN','TGKA','DELI','FIXR','VSEH',
    #     'PRMD','LSRG','SOFL','MTLR','APTK','HYDR',

    #     )
    # tickers = ('SBER','RUAL','TATN','ROSN','MTLR','MAGN',)
    folder_save = '_data_for_tests\data_stock_1m'
for ticker in tickers:
    if fut:
        loader = ApiMoexLoader(ticker,'RFUD','forts','futures')
    else:
        loader = ApiMoexLoader(ticker)
    loader.save_df(start_date,end_date,timeframe=1,sformat='parquet',folder_save=folder_save)
    # loader.save_df(start_date,timeframe=1,sformat='csv',folder_save=folder_save)





