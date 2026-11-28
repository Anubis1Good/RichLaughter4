"""evolution — нейроэволюция торговых стратегий (порт из _old_ai_ref).

Движок эволюции нейросетей: популяция -> оценка fitness через testing/CheckTETrader
(check_strategy_faster / check_strategy_window + process_old_type_result) -> отбор ->
элитизм + скрещивание весов + мутация весов/структуры + случайные особи.

Модули:
    nn_models.py    — нейросети NLSNN1 (MLP) и NLSNN1_LSTM (порт linear_models.py / lstm_models.py)
    features.py     — строго каузальный признаковый конвейер (rolling-окна + индикаторы zai_*)
    save_load.py    — сохранение/загрузка весов и конфига (порт utils.py старого проекта)
    evolutionist.py — движок эволюции (порт Evolutionist4)
    run_evolution.py— точка входа (порт single_evolution_lstm.py)

Лучшие модели сохраняются в evolution/saved_models/ и загружаются стратегией
STENN_EVOLUTION (strategies/STEs/STE_NN.py).
"""

from evolution.features import (
    EVOLUTION_ACTIONS,
    FEATURES_BASE,
    FeatureConfig,
    build_features,
    get_feature_sequence,
    get_feature_vector,
    normalize_sequence,
)
from evolution.nn_models import NLSNN1, NLSNN1_LSTM, build_model, transfer_weights
from evolution.save_load import (
    generate_neural_filename,
    load_neural_weights,
    save_neural_weights,
)
from evolution.evolutionist import EvolutionistTE, evaluate_bot

__all__ = [
    'EVOLUTION_ACTIONS', 'FEATURES_BASE', 'FeatureConfig', 'build_features',
    'get_feature_sequence', 'get_feature_vector', 'normalize_sequence',
    'NLSNN1', 'NLSNN1_LSTM', 'build_model', 'transfer_weights',
    'save_neural_weights', 'load_neural_weights', 'generate_neural_filename',
    'EvolutionistTE', 'evaluate_bot',
]
