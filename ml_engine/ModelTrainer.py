import os
import glob
import joblib
import numpy as np
import pandas as pd
from datetime import datetime
from typing import List, Optional, Union, Dict, Any

from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import classification_report, accuracy_score

from strategies.BaseMLTE import BaseMLTE


class ModelTrainer:
    """
    Универсальная машина обучения моделей для любых роботов на базе BaseMLTE.
    Берёт логику признаков (prepare_features) и разметки (prepare_target) из самого робота,
    обучает модель на длинной истории (по одной или нескольким бумагам) и сохраняет в .joblib.
    """

    def __init__(
        self,
        save_dir: str = 'ml_engine/saved_models',
        val_ratio: float = 0.2,
        embargo_bars: int = 50,
    ):
        self.save_dir = save_dir
        self.val_ratio = val_ratio
        self.embargo_bars = embargo_bars
        os.makedirs(self.save_dir, exist_ok=True)

    @staticmethod
    def _build_estimator(algo: str = 'hgb', model_params: Optional[Dict[str, Any]] = None):
        params = dict(model_params or {})
        algo = algo.lower()

        if algo == 'hgb':
            defaults = {
                'max_depth': 6,
                'learning_rate': 0.05,
                'max_iter': 200,
                'min_samples_leaf': 50,
                'l2_regularization': 1.0,
                'random_state': 42,
            }
            defaults.update(params)
            return HistGradientBoostingClassifier(**defaults)

        elif algo == 'rf':
            defaults = {
                'n_estimators': 200,
                'max_depth': 8,
                'min_samples_leaf': 30,
                'n_jobs': -1,
                'random_state': 42,
            }
            defaults.update(params)
            return RandomForestClassifier(**defaults)

        elif algo == 'dt':
            defaults = {
                'max_depth': 6,
                'min_samples_leaf': 30,
                'random_state': 42,
            }
            defaults.update(params)
            return DecisionTreeClassifier(**defaults)

        elif algo == 'lgbm':
            from lightgbm import LGBMClassifier
            defaults = {
                'n_estimators': 300,
                'max_depth': 6,
                'learning_rate': 0.05,
                'num_leaves': 31,
                'min_child_samples': 50,
                'random_state': 42,
                'verbose': -1,
            }
            defaults.update(params)
            return LGBMClassifier(**defaults)

        elif algo == 'catboost':
            from catboost import CatBoostClassifier
            defaults = {
                'iterations': 400,
                'depth': 6,
                'learning_rate': 0.05,
                'random_seed': 42,
                'verbose': 0,
            }
            defaults.update(params)
            return CatBoostClassifier(**defaults)

        raise ValueError(f"Неизвестный алгоритм '{algo}'. Доступные: 'hgb', 'rf', 'dt', 'lgbm', 'catboost'.")

    @staticmethod
    def _load_dataframe(file_path: str) -> pd.DataFrame:
        if file_path.endswith('.parquet'):
            df = pd.read_parquet(file_path)
        elif file_path.endswith('.csv'):
            df = pd.read_csv(file_path)
        else:
            raise ValueError(f"Неподдерживаемый формат файла: {file_path}")

        if 'ms' in df.columns:
            df['ms'] = pd.to_datetime(df['ms'])
            df = df.sort_values('ms').reset_index(drop=True)
        else:
            df = df.reset_index(drop=True)

        df['x'] = df.index
        if 'middle' not in df.columns and {'high', 'low'}.issubset(df.columns):
            df['middle'] = (df['high'] + df['low']) / 2.0
        if 'direction' not in df.columns and {'close', 'open'}.issubset(df.columns):
            df['direction'] = (df['close'] >= df['open']).astype(int) * 2 - 1
        return df

    def train_for_robot(
        self,
        robot: BaseMLTE,
        data_sources: Union[str, List[str]],
        save_name: str,
        algo: str = 'hgb',
        model_params: Optional[Dict[str, Any]] = None,
        balance_classes: bool = True,
    ) -> str:
        """
        Обучает модель под конкретного робота на одном или нескольких файлах истории.
        data_sources: путь к .parquet/.csv, список путей или маска вида '_data_for_tests/data_stock_5m/*.parquet'.
        """
        if isinstance(data_sources, str):
            files = sorted(glob.glob(data_sources)) if ('*' in data_sources or '?' in data_sources) else [data_sources]
        else:
            files = list(data_sources)

        if not files:
            raise FileNotFoundError(f"Не найдены файлы истории по источнику: {data_sources}")

        X_train_list, y_train_list = [], []
        X_val_list, y_val_list = [], []
        feature_cols: List[str] = []

        print(f"[ModelTrainer] Сбор датасета для {type(robot).__name__} из {len(files)} файл(ов)...")

        for fpath in files:
            df = self._load_dataframe(fpath)
            df_feat, cols = robot.prepare_features(df.copy())
            if not feature_cols:
                feature_cols = cols

            y_series = robot.prepare_target(df_feat.copy())

            dataset = df_feat[feature_cols].copy()
            dataset['__target__'] = y_series
            dataset = dataset.replace([np.inf, -np.inf], np.nan).dropna()

            if len(dataset) < 200:
                print(f"  [SKIP] {os.path.basename(fpath)}: мало валидных строк ({len(dataset)})")
                continue

            # Временное разбиение каждого инструмента на train и out-of-sample val с защитным зазором embargo
            split_idx = int(len(dataset) * (1.0 - self.val_ratio))
            train_part = dataset.iloc[:max(1, split_idx - self.embargo_bars)]
            val_part = dataset.iloc[split_idx:]

            X_train_list.append(train_part[feature_cols].astype(np.float64))
            y_train_list.append(train_part['__target__'])

            if not val_part.empty:
                X_val_list.append(val_part[feature_cols].astype(np.float64))
                y_val_list.append(val_part['__target__'])

            print(f"  + {os.path.basename(fpath)}: train={len(train_part)}, val={len(val_part)}")

        if not X_train_list:
            raise RuntimeError("Не удалось собрать ни одной обучающей выборки.")

        X_train = pd.concat(X_train_list, ignore_index=True)
        y_train = pd.concat(y_train_list, ignore_index=True)

        estimator = self._build_estimator(algo=algo, model_params=model_params)

        # Опциональная балансировка классов, чтобы редкие входы (Long/Short) не тонули в классе Hold (0)
        fit_kwargs = {}
        if balance_classes:
            from sklearn.utils.class_weight import compute_sample_weight
            fit_kwargs['sample_weight'] = compute_sample_weight(class_weight='balanced', y=y_train)

        print(f"[ModelTrainer] Обучение модели '{algo}' на {len(X_train)} барах ({len(feature_cols)} признаков)...")
        estimator.fit(X_train, y_train, **fit_kwargs)

        # Проверка на отложенной валидации (out-of-sample)
        val_metrics = {}
        if X_val_list:
            X_val = pd.concat(X_val_list, ignore_index=True)
            y_val = pd.concat(y_val_list, ignore_index=True)
            y_pred = estimator.predict(X_val)
            acc = accuracy_score(y_val, y_pred)
            val_metrics['val_accuracy'] = round(float(acc), 4)
            print(f"\n[ModelTrainer] Out-of-Sample Accuracy: {acc:.4f}")
            print(classification_report(y_val, y_pred, zero_division=0))

        # Сохранение модели и метаданных
        file_name = save_name if save_name.endswith('.joblib') else f"{save_name}.joblib"
        out_path = os.path.join(self.save_dir, file_name)

        bundle = {
            'model': estimator,
            'feature_cols': feature_cols,
            'classes': list(getattr(estimator, 'classes_', [])),
            'robot_class': type(robot).__name__,
            'algo': algo,
            'trained_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'train_rows': len(X_train),
            'sources_count': len(files),
            'val_metrics': val_metrics,
        }
        joblib.dump(bundle, out_path)
        print(f"[ModelTrainer] Модель успешно сохранена: {out_path}")
        return out_path
