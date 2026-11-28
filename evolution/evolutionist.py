"""evolution.evolutionist — движок нейроэволюции (порт _old_ai_ref/Evolutionist4.py).

Отличия от старого Evolutionist4 (все — под контракт RL4, см. PROJECT_CONTEXT.md):
1. Тестер: testing/CheckTETrader (check_strategy_faster / check_strategy_window) вместо
   старого CheckWSTrader; оценка особи — process_old_type_result().
2. Fitness: метрика 'total_fee_per' | 'total_abs_fee' минус штраф за просадку
   (max_dropdown, переведённый в % от средней цены) + фильтр по числу сделок
   (lower_limit/upper_limit — порт lower_limit/upper_limit старого кода).
3. Стратегия-обёртка — BaseTE-класс (STENN_EVOLUTION): нейросеть живёт в стратегии,
   т.к. preprocessing/`_get_action_from_row` контракта BaseTE.
4. Отбор поколения — только из результатов ТЕКУЩЕГО поколения (в старом коде выборка
   шла из объединённой с историей таблицы и могла выбрать 'name' устаревшей особи).
   Полная таблица с историей накапливается для отчётов и best-ever.
5. Добавлена мутация структуры (structure_mutation_prob): изменение размера/числа
   скрытых слоёв с переносом перекрывающихся весов (transfer_weights).
6. Pool-мультипроцессинг: df отдаётся воркерам один раз через initializer.
"""

import glob
import json
import os
import random
from collections import defaultdict
from time import time
from typing import Dict, List, Optional, Union

import numpy as np
import pandas as pd
import psutil
import torch
from multiprocessing import Pool

from tqdm import tqdm

from testing.CheckTETrader import CheckTETrader
from utils.work_dfs.load_df import simple_load_df

from evolution.features import EVOLUTION_ACTIONS, FeatureConfig
from evolution.nn_models import NLSNN1_LSTM, build_model, is_lstm_model, transfer_weights
from evolution.save_load import load_neural_weights, save_neural_weights


def evaluate_bot(trader: CheckTETrader, bot, kind_test: int = 0, metric: str = 'total_fee_per',
                 dd_penalty: float = 0.5, lower_limit: int = 0,
                 upper_limit: Optional[int] = None) -> Optional[dict]:
    """Оценка одной особи на переиспользуемом тестере (порт process_test).

    trader.ws подменяется на bot; состояние trade_data сбрасывается внутри
    check_strategy_faster/check_strategy_window (reload_data).
    Возвращает dict метрик с fitness или None (фильтр сделок / исключение).
    """
    try:
        trader.ws = bot
        if kind_test == 1:
            trader.check_strategy_window(normalization=False)
        else:
            trader.check_strategy_faster()

        trades, equity, equity_fee, longs, shorts, closes = trader.process_old_type_result()
        count = trades['count']
        if count < lower_limit:
            return None
        if upper_limit is not None and count > upper_limit:
            return None

        metric_value = trades[metric]
        mean_price = trader.mean_price if trader.mean_price else 0.0
        dd_per = trades['max_dropdown'] / mean_price * 100.0 if mean_price else 0.0
        return {
            'name': None,  # проставит вызывающий
            'fitness': metric_value - dd_penalty * dd_per,
            'total': trades['total'],
            'total_fee_per': trades['total_fee_per'],
            'total_abs_fee': trades['total_abs_fee'],
            'count': count,
            'max_dropdown': trades['max_dropdown'],
        }
    except Exception as e:
        print(f'Ошибка при оценке особи: {e}')
        return None


# ============================== MULTIPROCESSING (Windows spawn) ==============================

_POOL_CTX: Dict = {}


def _pool_init(df, fee, symbol, window, close_on_time, close_map, days_mode,
               slip_stop_delta, auto_take, kind_test, metric, dd_penalty,
               lower_limit, upper_limit):
    _POOL_CTX['trader'] = CheckTETrader(
        df, ws=None, fee=fee, symbol=symbol, close_on_time=close_on_time,
        close_map=close_map, days_mode=days_mode, window=window,
        slip_stop_delta=slip_stop_delta, auto_take=auto_take,
        measure_time=False, use_tqdm=False,
    )
    _POOL_CTX['args'] = (kind_test, metric, dd_penalty, lower_limit, upper_limit)


def _pool_worker(args):
    idx, bot = args
    kind_test, metric, dd_penalty, lower_limit, upper_limit = _POOL_CTX['args']
    res = evaluate_bot(_POOL_CTX['trader'], bot, kind_test=kind_test, metric=metric,
                       dd_penalty=dd_penalty, lower_limit=lower_limit, upper_limit=upper_limit)
    if res is not None:
        res['name'] = idx
    return res


# ======================================= EVOLUTIONIST =======================================

class EvolutionistTE:
    """Эволюционный алгоритм для оптимизации нейросетевых стратегий (порт Evolutionist4).

    Особь = стратегия (BaseTE) с нейросетью policy_model. Оценка — исторический тестер RL4.
    Поколение: отбор топ-25% -> элита (10%) + скрещивание (n//3) + мутации (n//3) + случайные.
    """

    def __init__(self,
                 n_individuals: int,
                 raw_file: Union[str, pd.DataFrame],
                 strategy_class=None,
                 param: Optional[dict] = None,
                 feature_cfg: Optional[FeatureConfig] = None,
                 use_pos: bool = True,
                 nn_class: Union[str, type] = 'NLSNN1',
                 hidden_archs: List[int] = (64, 32),
                 # LSTM параметры
                 lstm_hidden_dim: int = 64,
                 lstm_num_layers: int = 2,
                 lstm_sequence_length: int = 20,
                 lstm_use_attention: bool = True,
                 lstm_bidirectional: bool = False,
                 # параметры теста (CheckTETrader)
                 ticker: str = 'Test',
                 fee: float = 0.0002,
                 window: int = 150,
                 close_on_time: bool = True,
                 close_map=((22, 30), (22, 30), (22, 30), (22, 30), (22, 30), (17, 30), (17, 30)),
                 days_mode=None,
                 slip_stop_delta: int = 1,
                 auto_take: int = 1,
                 kind_test: int = 0,
                 # fitness
                 metric: str = 'total_fee_per',
                 dd_penalty: float = 0.5,
                 lower_limit: Optional[int] = None,
                 upper_limit: Optional[int] = None,
                 # настройки ГА
                 mutation_rate: float = 0.15,
                 mutation_scale: float = 0.1,
                 structure_mutation_prob: float = 0.05,
                 elite_frac: float = 0.1,
                 need_adapt: bool = False,
                 init_population_dir: Optional[str] = None,
                 # сохранение/инфраструктура
                 n_jobs: Union[int, str] = 1,
                 n_save_cores: int = 1,
                 step_save: int = 5,
                 save_positive_only: bool = True,
                 out_dir: str = 'evolution/saved_models',
                 run_name: Optional[str] = None,
                 use_tqdm: bool = True,
                 seed: Optional[int] = None):
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)
            torch.manual_seed(seed)

        if strategy_class is None:
            # ленивый импорт, чтобы движок можно было использовать и без strategies
            from strategies.STEs.STE_NN import STENN_EVOLUTION
            strategy_class = STENN_EVOLUTION

        self.n_individuals = int(n_individuals)
        self.out_dir = out_dir
        self.step_save = int(step_save)
        self.save_positive_only = bool(save_positive_only)
        self.current_generation = 0
        self.strategy_class = strategy_class
        self.nn_class = nn_class
        self.hidden_archs = list(hidden_archs)
        self.use_tqdm = use_tqdm

        self.lstm_hidden_dim = lstm_hidden_dim
        self.lstm_num_layers = lstm_num_layers
        self.lstm_sequence_length = lstm_sequence_length
        self.lstm_use_attention = lstm_use_attention
        self.lstm_bidirectional = lstm_bidirectional

        # Настройки теста
        self.kind_test = int(kind_test)
        self.window = int(window)
        self.close_on_time = close_on_time
        self.close_map = close_map
        self.days_mode = days_mode
        self.slip_stop_delta = slip_stop_delta
        self.auto_take = auto_take
        self.ticker = ticker
        self.fee = fee

        # Fitness
        if metric not in ('total_fee_per', 'total_abs_fee'):
            raise ValueError(f"metric должен быть 'total_fee_per' или 'total_abs_fee', получен {metric}")
        self.metric = metric
        self.dd_penalty = dd_penalty
        self.lower_limit = 0 if lower_limit is None else int(lower_limit)
        self.upper_limit = np.inf if upper_limit is None else int(upper_limit)

        # Настройки генетического алгоритма
        self.mutation_rate = mutation_rate
        self.mutation_scale = mutation_scale
        self.structure_mutation_prob = structure_mutation_prob
        self.elite_size = max(1, int(self.n_individuals * elite_frac))
        self.need_adapt = need_adapt
        self.fitness_scores: Dict[int, float] = {}
        self._best_ever: Optional[dict] = None  # {'fitness', 'state_dict', 'metadata', 'name'}

        # Мультипроцессинг
        if n_jobs == 'auto':
            phys_cores = psutil.cpu_count(logical=False) or 1
            self.n_jobs = max(1, min(phys_cores - n_save_cores, self.n_individuals))
        else:
            self.n_jobs = max(1, int(n_jobs))

        # Данные и параметры стратегии
        self.param = dict(param) if param else {}
        self._load_data(raw_file)

        base_cfg = feature_cfg if feature_cfg is not None else getattr(strategy_class, 'feature_cfg', None)
        if base_cfg is None:
            base_cfg = FeatureConfig()
        self.feature_cfg: FeatureConfig = base_cfg.with_pos(use_pos)
        self.n_features = len(self.feature_cfg.features)

        # Инициализация популяции
        self.population = self._initialize_population(init_population_dir)

        # Пути сохранения
        self._setup_paths(run_name)

    # --------------------------------- данные и пути ---------------------------------

    def _load_data(self, raw_file):
        if isinstance(raw_file, pd.DataFrame):
            self.df = raw_file.copy()
        else:
            self.df = simple_load_df(raw_file)
        self.name_bot = f'{self.strategy_class.__name__}_{self.nn_class if isinstance(self.nn_class, str) else self.nn_class.__name__}'

        # Переиспользуемый тестер (поколение особей оценивается подменой trader.ws)
        self.trader = CheckTETrader(
            self.df, ws=None, fee=self.fee, symbol=self.ticker,
            close_on_time=self.close_on_time, close_map=self.close_map,
            days_mode=self.days_mode, window=self.window,
            slip_stop_delta=self.slip_stop_delta, auto_take=self.auto_take,
            measure_time=False, use_tqdm=False,
        )

    def _setup_paths(self, run_name):
        name = run_name or f'{self.name_bot}_{int(time())}'
        self.path = os.path.join(self.out_dir, name)
        self.path_models = os.path.join(self.path, 'models')
        self.path_data = os.path.join(self.path, 'data')
        self.path_generations = os.path.join(self.path, 'generations')
        for p in (self.path, self.path_models, self.path_data, self.path_generations):
            os.makedirs(p, exist_ok=True)

    def get_iterator(self, data):
        return tqdm(data, desc=f'Поколение {self.current_generation}') if self.use_tqdm else data

    # ---------------------------------- популяция ----------------------------------

    def _build_model_from_cfg(self):
        """Случайная модель по настройкам движка (порт ветки LSTM/MLP из _create_random_bots)."""
        return build_model(
            self.nn_class, input_dim=self.n_features, hidden_layers=self.hidden_archs,
            output_dim=len(EVOLUTION_ACTIONS),
            hidden_dim=self.lstm_hidden_dim, num_layers=self.lstm_num_layers,
            sequence_length=self.lstm_sequence_length,
            use_attention=self.lstm_use_attention, bidirectional=self.lstm_bidirectional,
        )

    def _make_bot(self, model=None):
        """Стратегия-особь: BaseTE-класс с нейросетью (порт создания ботов старого кода)."""
        return self.strategy_class(
            self.ticker, None, None, None, None,
            model_path=None, policy_model=model,
            feature_cfg=self.feature_cfg, **self.param,
        )

    def _initialize_population(self, init_population_dir) -> List:
        population = []

        if init_population_dir and os.path.exists(init_population_dir):
            population = self._load_population_from_dir(init_population_dir)

        remaining = self.n_individuals - len(population)
        for _ in range(max(0, remaining)):
            population.append(self._make_bot(self._build_model_from_cfg()))

        if len(population) > self.n_individuals:
            population = population[:self.n_individuals]
        return population

    def _load_population_from_dir(self, directory) -> List:
        """Старт популяции из готовых чекпоинтов (порт _load_population_from_dir)."""
        bots = []
        for i, model_path in enumerate(sorted(glob.glob(os.path.join(directory, '*.pth')))):
            if i >= self.n_individuals:
                break
            try:
                model, _meta = load_neural_weights(model_path)
                bots.append(self._make_bot(model))
                print(f'Загружена модель {len(bots)}: {os.path.basename(model_path)}')
            except Exception as e:
                print(f'Ошибка загрузки {model_path}: {e}')
        return bots

    # ------------------------------ операции над особями ------------------------------

    def _model_like(self, model):
        """Новая случайная модель той же архитектуры (MLP/LSTM) без копирования весов."""
        if is_lstm_model(model):
            return build_model(
                type(model), input_dim=model.input_dim, hidden_layers=None,
                output_dim=model.output_dim, hidden_dim=model.hidden_dim,
                num_layers=model.num_layers, sequence_length=model.sequence_length,
                use_attention=getattr(model, 'use_attention', True),
                bidirectional=getattr(model, 'bidirectional', False),
            )
        return build_model(type(model), input_dim=model.input_dim,
                           hidden_layers=model.hidden_layers, output_dim=model.output_dim)

    def _copy_bot(self, bot):
        """Глубокая копия особи (порт _copy_bot)."""
        try:
            model = bot.model
            if model is None:
                return self._make_bot(self._build_model_from_cfg())
            copied_model = self._model_like(model)
            copied_model.load_state_dict(model.state_dict())
            return self._make_bot(copied_model)
        except Exception as e:
            print(f'Ошибка копирования особи: {e}')
            return self._make_bot(self._build_model_from_cfg())

    def crossover_neuro(self, bot1, bot2):
        """Скрещивание весов двух нейросетей (uniform crossover, порт crossover_neuro).

        Тензоры с одинаковой формой смешиваются маской 50/50; при несовпадении
        структур (после мутации структуры) ребёнок берёт форму родителя 1, а от
        родителя 2 забирает только совпадающие тензоры.
        """
        try:
            model1, model2 = bot1.model, bot2.model
            if model1 is None or model2 is None:
                return self._make_bot(self._build_model_from_cfg())

            child_model = self._model_like(model1)
            child_sd = child_model.state_dict()
            sd1, sd2 = model1.state_dict(), model2.state_dict()

            for key in child_sd:
                if (key in sd1 and key in sd2
                        and sd1[key].shape == child_sd[key].shape
                        and sd2[key].shape == child_sd[key].shape):
                    mask = torch.rand_like(child_sd[key]) > 0.5
                    child_sd[key] = torch.where(mask, sd1[key], sd2[key])
                elif key in sd1 and sd1[key].shape == child_sd[key].shape:
                    child_sd[key] = sd1[key].clone()
            child_model.load_state_dict(child_sd)
            return self._make_bot(child_model)
        except Exception as e:
            print(f'Ошибка при скрещивании: {e}')
            return self._copy_bot(bot1)

    def mutate_structure(self, model):
        """Мутация структуры: изменение размера/числа скрытых слоёв с переносом весов.

        Для MLP: удалить слой или изменить ширину случайного слоя.
        Для LSTM: изменить hidden_dim или число слоёв.
        """
        if is_lstm_model(model):
            hidden_dim = model.hidden_dim + random.choice((-32, -16, 16, 32))
            hidden_dim = max(4, hidden_dim)
            num_layers = model.num_layers
            if random.random() < 0.3:
                num_layers = max(1, num_layers + random.choice((-1, 1)))
            child = build_model(
                type(model), input_dim=model.input_dim, hidden_layers=None,
                output_dim=model.output_dim, hidden_dim=hidden_dim,
                num_layers=num_layers, sequence_length=model.sequence_length,
                use_attention=getattr(model, 'use_attention', True),
                bidirectional=getattr(model, 'bidirectional', False),
            )
        else:
            arch = [h for h in model.hidden_layers]
            if len(arch) > 1 and random.random() < 0.3:
                arch.pop(random.randrange(len(arch)))  # удаление слоя
            else:
                i = random.randrange(len(arch))
                arch[i] = max(4, arch[i] + random.choice((-16, -8, 8, 16)))  # изменение ширины
            child = build_model(type(model), input_dim=model.input_dim,
                                hidden_layers=arch, output_dim=model.output_dim)
        transfer_weights(model, child)
        return child

    def mutate_neuro(self, bot, mutation_rate=None, mutation_scale=None):
        """Мутация особи (порт mutate_neuro). С вероятностью structure_mutation_prob
        мутирует структура (размеры слоёв), иначе — гауссова мутация весов."""
        mutation_rate = self.mutation_rate if mutation_rate is None else mutation_rate
        mutation_scale = self.mutation_scale if mutation_scale is None else mutation_scale

        try:
            model = bot.model
            if model is None:
                return self._make_bot(self._build_model_from_cfg())

            if random.random() < self.structure_mutation_prob:
                mutated_model = self.mutate_structure(model)
            else:
                mutated_model = self._model_like(model)
                with torch.no_grad():
                    for param_src, param_dst in zip(model.parameters(), mutated_model.parameters()):
                        param_dst.data.copy_(param_src.data)
                        mask = torch.rand_like(param_src.data) < mutation_rate
                        noise = torch.randn_like(param_src.data) * mutation_scale
                        param_dst.data[mask] += noise[mask]

            return self._make_bot(mutated_model)
        except Exception as e:
            print(f'Ошибка при мутации: {e}')
            return self._copy_bot(bot)

    # ---------------------------------- оценка ----------------------------------

    def make_step(self, old_top: Optional[pd.DataFrame] = None):
        """Оценка поколения (порт make_step). Возвращает
        (best_indices, df_полная_история, bots_dict)."""
        if old_top is None:
            old_top = pd.DataFrame()
        bots_dict = {i: bot for i, bot in enumerate(self.population)}
        results = []

        if self.n_jobs > 1:
            args = [(idx, bot) for idx, bot in enumerate(self.population)]
            with Pool(processes=self.n_jobs, initializer=_pool_init,
                      initargs=(self.df, self.fee, self.ticker, self.window, self.close_on_time,
                                self.close_map, self.days_mode, self.slip_stop_delta, self.auto_take,
                                self.kind_test, self.metric, self.dd_penalty,
                                self.lower_limit, None if np.isinf(self.upper_limit) else self.upper_limit)) as pool:
                for res in pool.imap_unordered(_pool_worker, args):
                    if res:
                        results.append(res)
        else:
            for idx, bot in self.get_iterator(list(enumerate(self.population))):
                res = evaluate_bot(self.trader, bot, kind_test=self.kind_test, metric=self.metric,
                                   dd_penalty=self.dd_penalty, lower_limit=self.lower_limit,
                                   upper_limit=None if np.isinf(self.upper_limit) else self.upper_limit)
                if res:
                    res['name'] = idx
                    results.append(res)

        for res in results:
            self.fitness_scores[res['name']] = res['fitness']

        cur_df = pd.DataFrame(results)
        if cur_df.empty:
            print('Нет валидных результатов')
            return np.array([]), old_top, bots_dict

        # Полная таблица истории (для отчётов), отбор — только из текущего поколения
        df = pd.concat([old_top, cur_df], axis=0, ignore_index=True)
        df = df.drop_duplicates(subset=['fitness', 'count'], keep='first')
        df = df.sort_values('fitness', ascending=False).reset_index(drop=True)

        cur_sorted = cur_df.sort_values('fitness', ascending=False).reset_index(drop=True)
        selection_size = max(1, len(cur_sorted.index) // 4)
        best_indices = cur_sorted.head(selection_size)['name'].to_numpy()

        # best-ever: снапшот весов лучшей особи
        best_row = cur_sorted.iloc[0]
        if self._best_ever is None or best_row['fitness'] > self._best_ever['fitness']:
            best_bot = bots_dict[int(best_row['name'])]
            if best_bot.model is not None:
                self._best_ever = {
                    'fitness': float(best_row['fitness']),
                    'name': int(best_row['name']),
                    'state_dict': {k: v.detach().cpu().clone() for k, v in best_bot.model.state_dict().items()},
                    'metadata': self._model_metadata(best_bot, best_row),
                }

        return best_indices, df, bots_dict

    def update_generation(self, best_indices: np.ndarray, bots_dict: Dict):
        """Обновление поколения на основе лучших особей (порт update_generation):
        элита + скрещивание + мутации + случайные новые особи."""
        if len(best_indices) == 0:
            print('Нет лучших особей для отбора')
            return

        best_bots = [bots_dict[idx] for idx in best_indices if idx in bots_dict]
        if not best_bots:
            print('Не удалось получить лучших ботов')
            return

        new_population = []

        # 1. Элитизм — лучшие без изменений
        elite_size = min(len(best_bots), self.elite_size)
        new_population.extend(best_bots[:elite_size])

        # 2. Скрещивание лучших между собой
        crossover_count = min(len(best_bots), self.n_individuals // 3)
        for _ in range(crossover_count):
            parent1 = random.choice(best_bots)
            parent2 = random.choice(best_bots)
            new_population.append(self.crossover_neuro(parent1, parent2))

        # 3. Мутация лучших (весов, изредка — структуры)
        mutate_count = min(len(best_bots), self.n_individuals // 3)
        for _ in range(mutate_count):
            parent = random.choice(best_bots)
            new_population.append(self.mutate_neuro(parent))

        # 4. Случайные новые особи
        remaining = self.n_individuals - len(new_population)
        for _ in range(max(0, remaining)):
            new_population.append(self._make_bot(self._build_model_from_cfg()))

        self.population = new_population
        self.current_generation += 1

        if self.need_adapt:
            self._adapt_parameters()

    def _adapt_parameters(self):
        """Адаптация параметров мутации (порт _adapt_parameters)."""
        self.mutation_rate *= 0.99
        self.mutation_scale *= 0.99

    # --------------------------------- сохранение ---------------------------------

    def _model_metadata(self, bot, row) -> dict:
        return {
            'generation': self.current_generation,
            'fitness': float(row['fitness']),
            'metric': self.metric,
            'metric_value': float(row['metric_value']) if 'metric_value' in row else float(row[self.metric]),
            'max_dropdown': float(row['max_dropdown']),
            'count_trades': int(row['count']),
            'feature_cfg': self.feature_cfg.to_dict(),
            'actions': list(EVOLUTION_ACTIONS),
            'n_individuals': self.n_individuals,
            'ws_class': self.strategy_class.__name__,
        }

    def save_files(self, results_df: pd.DataFrame, bots_dict: Dict):
        """Сохранение результатов: топ-5 моделей поколения + best.pth + gen json + csv."""
        if results_df.empty:
            print('Нет данных для сохранения')
            return

        timestamp = str(int(time()))
        saved_models = []

        # Топ-5 среди особей ТЕКУЩЕЙ популяции (строки истории с чужими name пропускаются)
        saved_count = 0
        for _, row in results_df.iterrows():
            if saved_count >= 5:
                break
            if self.save_positive_only and row['fitness'] < 0:
                continue
            bot = bots_dict.get(int(row['name']))
            if bot is None or bot.model is None:
                continue

            score_str = f"{row['fitness']:+.2f}".replace('.', 'p').replace('-', 'm').replace('+', '')
            fname = f'evo_fit_{score_str}_count_{int(row["count"])}_{timestamp}.pth'
            model_path = os.path.join(self.path_models, fname)
            save_neural_weights(bot.model, model_path, self._model_metadata(bot, row))
            saved_models.append({'rank': saved_count + 1, 'filename': fname, 'fitness': float(row['fitness'])})
            saved_count += 1

        # Лучшая модель за всю эволюцию: в папку запуска и на верхний уровень saved_models
        if self._best_ever is not None:
            best_model = self._model_like_from_state(self._best_ever)
            best_meta = dict(self._best_ever['metadata'])
            best_meta['is_best_ever'] = True
            best_meta['timestamp'] = timestamp
            save_neural_weights(best_model, os.path.join(self.path, 'best.pth'), best_meta)
            save_neural_weights(best_model, os.path.join(self.out_dir, 'best.pth'), best_meta)

        # Таблица результатов
        results_path = os.path.join(self.path_data, f'results_{timestamp}.csv')
        results_df.to_csv(results_path, index=False)

        # Информация о поколении
        gen_info = {
            'generation': self.current_generation,
            'n_individuals': len(self.population),
            'best_score': float(results_df['fitness'].iloc[0]),
            'top5_scores': [float(x) for x in results_df['fitness'].head(5)],
            'timestamp': timestamp,
            'saved_models': saved_models,
            'parameters': {
                'mutation_rate': self.mutation_rate,
                'mutation_scale': self.mutation_scale,
                'structure_mutation_prob': self.structure_mutation_prob,
                'metric': self.metric,
                'dd_penalty': self.dd_penalty,
            },
        }
        gen_path = os.path.join(self.path_generations, f'generation_{timestamp}.json')
        with open(gen_path, 'w', encoding='utf-8') as f:
            json.dump(gen_info, f, indent=2, ensure_ascii=False, default=str)

        print(f'Сохранены результаты поколения {self.current_generation}: {self.path}')

    def _model_like_from_state(self, best_ever: dict):
        """Восстановление модели из снапшота best-ever (архитектура — случайной модели того же класса)."""
        # архетип берём из текущей популяции, чтобы точно повторить класс и LSTM-параметры
        arch_model = None
        for bot in self.population:
            if bot.model is not None:
                arch_model = bot.model
                break
        if arch_model is None:
            arch_model = self._build_model_from_cfg()
        model = self._model_like(arch_model)
        model.load_state_dict(best_ever['state_dict'])
        model.eval()
        return model

    # --------------------------------- основной цикл ---------------------------------

    def evolution(self, epochs: int = 50) -> pd.DataFrame:
        """Основной цикл эволюции (порт evolution)."""
        print('\n' + '=' * 60)
        print(f'ЗАПУСК НЕЙРО-ЭВОЛЮЦИИ: {self.name_bot}')
        print('=' * 60)
        print(f'Стратегия: {self.strategy_class.__name__}')
        print(f'Нейросеть: {self.nn_class if isinstance(self.nn_class, str) else self.nn_class.__name__}')
        print(f'Особей: {self.n_individuals} | Признаков: {self.n_features} (pos={self.feature_cfg.use_pos})')
        print(f'Архитектура: {self.hidden_archs}')
        print(f'Тест: {["faster", "window"][self.kind_test]} (window={self.window})')
        print(f'Fitness: {self.metric} - {self.dd_penalty} * dropdown% | сделок в [{self.lower_limit}, {self.upper_limit}]')
        print(f'Save dir: {self.path}')
        print('=' * 60)

        start_time = time()
        df = pd.DataFrame()

        try:
            for epoch in range(epochs):
                print(f'\n--- Поколение {self.current_generation + 1}/{epochs} ---')

                best_indices, df, bots_dict = self.make_step(df)

                if len(best_indices) == 0:
                    print('Нет валидных результатов, поколение пропущено')
                    continue

                if epoch % self.step_save == 0:
                    self.save_files(df, bots_dict)

                self.update_generation(best_indices, bots_dict)

                if not df.empty:
                    best = df.iloc[0]
                    print(f'Лучший: ID={best["name"]} | fitness={best["fitness"]:.2f} | '
                          f'{self.metric}={best[self.metric]:.2f} | Сделок={int(best["count"])}')
                    print(f'Мутация: rate={self.mutation_rate:.3f} | scale={self.mutation_scale:.3f}')

        except KeyboardInterrupt:
            print('\nЭволюция прервана пользователем! Сохранение текущего состояния...')
            if not df.empty:
                self.save_files(df, locals().get('bots_dict', {}))

        print('\n' + '=' * 60)
        print('ЭВОЛЮЦИЯ ЗАВЕРШЕНА')
        print(f'Пройдено поколений: {self.current_generation} | Время: {(time() - start_time):.1f} c')
        if not df.empty:
            print(f'Лучший результат: {df["fitness"].iloc[0]:.2f} | Сделок: {int(df["count"].iloc[0])}')
        print('=' * 60)

        return df
