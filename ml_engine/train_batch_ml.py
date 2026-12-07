import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


from datetime import datetime
from typing import List, Union, Optional, Dict, Any

from ml_engine.ModelTrainer import ModelTrainer
from strategies.BaseMLTE import BaseMLTE
from strategies.STEs.STE_ML10_19 import STEML3_RAPTOR
from strategies.STEs.STE_ML10_19 import STEML4_SMCVSA
from strategies.STEs.STE_ML10_19 import STEML5_APEX
from strategies.STEs.STE_ML10_19 import STEML6_HARDLOCK
from strategies.STEs.STE_ML10_19 import STEML6_SOFTLOCK


ALL_ALGOS = ['hgb', 'lgbm', 'catboost', 'rf', 'dt']


def train_all_algos_for_robot(
    robot: BaseMLTE,
    data_sources: Union[str, List[str]],
    base_name: str,
    algos: Optional[List[str]] = None,
    algo_params: Optional[Dict[str, Dict[str, Any]]] = None,
    val_ratio: float = 0.2,
    embargo_bars: int = 60,
) -> Dict[str, str]:
    """
    Обучает сразу все указанные алгоритмы (algos) для ОДНОГО конкретного робота
    и сохраняет каждую модель в формате: {base_name}_{algo}_{ДДММГГ}.joblib
    Возвращает словарь {algo: saved_path}.
    """
    target_algos = algos or ALL_ALGOS
    params_map = algo_params or {}
    date_str = datetime.now().strftime('%d%m%y')  # Формат 071226

    trainer = ModelTrainer(val_ratio=val_ratio, embargo_bars=embargo_bars)
    saved_models: Dict[str, str] = {}

    print(f"\n================ МУЛЬТИ-ОБУЧЕНИЕ ДЛЯ {type(robot).__name__} (дата: {date_str}) ================")

    for algo in target_algos:
        save_name = f"{base_name}_{algo}_{date_str}"
        print(f"\n>>> [{algo.upper()}] Сохранение в: {save_name}.joblib")
        try:
            out_path = trainer.train_for_robot(
                robot=robot,
                data_sources=data_sources,
                save_name=save_name,
                algo=algo,
                model_params=params_map.get(algo),
            )
            saved_models[algo] = out_path
        except Exception as e:
            print(f"[ERROR] Ошибка при обучении алгоритма '{algo}': {e}")

    print("\n================ ИТОГ СОХРАНЁННЫХ МОДЕЛЕЙ ================")
    for algo, path in saved_models.items():
        print(f"  {algo:<10} -> {path}")

    return saved_models


if __name__ == '__main__':
    # Передаём конкретного робота (например, STEML5_APEX)
    # robot_apex = STEML5_APEX(
    #     period=55,
    #     n_std=3.0,
    #     period_fast=14,
    #     period_slow=45,
    #     mode_ideal=0,
    # )

    # # Обучаем все модели ('hgb', 'lgbm', 'catboost', 'rf', 'dt') под этого робота
    # # Имена файлов получатся вида: apex5_stocks_hgb_071226.joblib, apex5_stocks_lgbm_071226.joblib и т.д.
    # train_all_algos_for_robot(
    #     robot=robot_apex,
    #     data_sources=r'_data_for_tests\\for_ml_train\*.parquet',
    #     base_name='apex5_stocks',
    #     algos=['hgb', 'lgbm', 'catboost', 'rf', 'dt'],
    # )
    # robot_hl = STEML6_HARDLOCK(
    #     period_target=55,
    #     n_std_target=3.0,
    #     mode_ideal=0,
    #     period_rsi=14,
    #     period_wzz=55,
    #     frac_wzz=0.10,
    #     n_wzp=6,
    #     threshold_p18=0.20,
    #     period_cdv_rsi=14,
    #     period_velcro=15,
    #     period_pdl=20,
    #     period_rpdl=20,
    #     period_chop=14,
    #     period_adx=14,
    #     period_ii=14,
    #     period_bb=20,
    #     mult_bb=2.0,
    # )
    # train_all_algos_for_robot(
    #     robot=robot_hl,
    #     data_sources=r'_data_for_tests\for_ml_train\*.parquet',
    #     base_name='hardlock_stocks',
    #     algos=['hgb', 'lgbm', 'catboost', 'rf'],
    # )

    robot_sl = STEML6_SOFTLOCK(
        period_target=55,
        n_std_target=3.0,
        mode_ideal=0,
        period_rsi=14,
        period_cdv_rsi=14,
        period_velcro=15,
        period_pdl=20,
        period_rpdl=20,
        period_chop=14,
        period_adx=14,
        period_ii=14,
        period_bb=20,
        mult_bb=2.0,
    )
    train_all_algos_for_robot(
        robot=robot_sl,
        data_sources=r'_data_for_tests\for_ml_train\*.parquet',
        base_name='softlock_stocks',
        algos=['hgb', 'lgbm', 'catboost'],
    )