import os
import joblib
import numpy as np
import pandas as pd
from typing import List, Tuple, Optional, Dict, Any
from strategies.BaseTE import BaseTE


# Глобальный кэш загруженных моделей в RAM, чтобы Optuna и OnlineSimTrader не читали диск повторно
_MODEL_CACHE: Dict[str, Dict[str, Any]] = {}


class BaseMLTE(BaseTE):
    """
    Базовый класс для всех роботов, использующих предобученные ML-модели.
    Наследник обязан реализовать:
      - prepare_features(self, df) -> Tuple[pd.DataFrame, List[str]]
      - prepare_target(self, df) -> pd.Series
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        model_name: Optional[str] = None,
        prob_threshold: float = 0.55,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}
        self.model_name = model_name
        self.prob_threshold = float(prob_threshold)
        self.model = None
        self.feature_cols: List[str] = []
        self.classes_: List[Any] = []

        if self.model_name:
            self.load_model(self.model_name)

    @staticmethod
    def resolve_model_path(model_name: str) -> str:
        if os.path.isfile(model_name):
            return model_name
        base_dir = os.path.join('ml_engine', 'saved_models')
        candidate = model_name if model_name.endswith('.joblib') else f"{model_name}.joblib"
        full_path = os.path.join(base_dir, candidate)
        if not os.path.isfile(full_path):
            raise FileNotFoundError(f"Файл предобученной ML-модели не найден: {full_path}")
        return full_path

    def load_model(self, model_name: str):
        path = self.resolve_model_path(model_name)
        mtime = os.path.getmtime(path)
        cache_key = f"{path}:{mtime}"

        if cache_key not in _MODEL_CACHE:
            bundle = joblib.load(path)
            _MODEL_CACHE[cache_key] = bundle

        bundle = _MODEL_CACHE[cache_key]
        self.model = bundle['model']
        if hasattr(self.model, 'n_jobs'):
            self.model.n_jobs = 1
        self.feature_cols = bundle['feature_cols']
        self.classes_ = list(getattr(self.model, 'classes_', bundle.get('classes', [])))

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        Считает СТРОГО КАУЗАЛЬНЫЕ признаки (без заглядывания в будущее).
        Должен вернуть (df_with_features, list_of_feature_names).
        """
        raise NotImplementedError("Метод prepare_features должен быть реализован в наследнике BaseMLTE.")

    def prepare_target(self, df: pd.DataFrame) -> pd.Series:
        """
        Размечает целевую переменную y на историческом датафрейме (вызывается ТОЛЬКО при обучении).
        Стандартные классы: 2 (Long), 1 (Short), 0 (Hold / нейтрально).
        """
        raise NotImplementedError("Метод prepare_target должен быть реализован в наследнике BaseMLTE.")

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        pdata = {}
        df = tdata['chart']
        df, feat_cols = self.prepare_features(df)
        cols_to_use = self.feature_cols if self.feature_cols else feat_cols

        df['signal'] = 0
        df['signal_prob'] = 0.0

        if self.model is not None and not df.empty:
            X = df[cols_to_use].replace([np.inf, -np.inf], np.nan)
            valid_mask = ~X.isna().any(axis=1)

            if valid_mask.any():
                X_valid = X.loc[valid_mask].astype(np.float64)

                if hasattr(self.model, 'predict_proba') and len(self.classes_) > 0:
                    probs = self.model.predict_proba(X_valid)
                    max_idx = np.argmax(probs, axis=1)
                    max_probs = probs[np.arange(len(probs)), max_idx]
                    pred_classes = np.array([self.classes_[i] for i in max_idx])

                    # Фильтруем по порогу уверенности prob_threshold
                    final_preds = np.where(max_probs >= self.prob_threshold, pred_classes, 0)
                    df.loc[valid_mask, 'signal'] = final_preds
                    df.loc[valid_mask, 'signal_prob'] = max_probs
                else:
                    df.loc[valid_mask, 'signal'] = self.model.predict(X_valid)
                    df.loc[valid_mask, 'signal_prob'] = 1.0

        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
