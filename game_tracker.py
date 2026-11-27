import matplotlib
matplotlib.use('Agg')  # Неинтерактивный бэкенд для работы без GUI
import matplotlib.pyplot as plt
import pandas as pd
import sys
import os
from typing import Optional, Tuple

# Математика вынесена в лёгкий модуль без matplotlib (его импортирует сервер).
# Здесь — реэкспорт для обратной совместимости CLI.
from game_math import (
    get_event_abs_time,
    fetch_game_data,
    fetch_play_log,
    extract_events,
    process_score_events,
)


def create_progression_chart(game_id: str, data: dict, team1_name: str, team2_name: str, 
                             output_path: str) -> str:
    """Создаёт график прогрессии счёта и сохраняет в файл"""
    time_points = data['time_points']
    score_a = data['score_a']
    score_b = data['score_b']
    
    plt.style.use('dark_background')
    fig, ax1 = plt.subplots(figsize=(12, 6))
    
    ax1.step(time_points, score_a, label=team1_name, color='#00aaff', linewidth=2, where='post')
    ax1.step(time_points, score_b, label=team2_name, color='#ff4400', linewidth=2, where='post')
    
    for p in [10, 20, 30, 40]:
        plt.axvline(x=p, color='white', linestyle='--', alpha=0.2)
    
    ax1.set_title(f"SCORE TRACKER: {game_id}", fontsize=14, color='white')
    ax1.set_xlabel("Минуты матча")
    ax1.set_ylabel("Очки")
    ax1.legend()
    ax1.grid(True, alpha=0.1)
    
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    
    return output_path


def create_lead_chart(game_id: str, data: dict, team1_name: str, team2_name: str,
                      output_path: str) -> str:
    """Создаёт график разницы в счёте и сохраняет в файл"""
    time_points = data['time_points']
    lead_margin = data['lead_margin']
    
    plt.figure(figsize=(12, 5))
    
    lead_series = pd.Series(lead_margin)
    plt.fill_between(time_points, lead_margin, 0,
                     where=(lead_series >= 0),
                     step='post', color='#f0e442', alpha=0.8, label=team1_name)
    plt.fill_between(time_points, lead_margin, 0,
                     where=(lead_series < 0),
                     step='post', color='#0072b2', alpha=0.8, label=team2_name)
    
    plt.axhline(y=0, color='white', linewidth=1)
    
    min_margin = int(min(lead_margin)) - 5
    max_margin = int(max(lead_margin)) + 10
    plt.yticks(range(min_margin, max_margin, 5))
    
    for p in [10, 20, 30, 40]:
        plt.axvline(x=p, color='white', linestyle='--', alpha=0.2)
    
    plt.title(f"LEAD TRACKER: {team1_name} vs {team2_name}", fontsize=14)
    plt.ylabel("РАЗНИЦА В СЧЕТЕ")
    plt.grid(True, axis='y', alpha=0.1)
    
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    return output_path


def build_game_charts(game_id: str, verbose: bool = True) -> Optional[Tuple[str, str]]:
    """
    Основная функция для построения графиков матча.
    
    Args:
        game_id: ID матча
        verbose: Выводить ли сообщения в консоль
    
    Returns:
        Кортеж (путь_к_графику_прогрессии, путь_к_графику_разницы) или None при ошибке
    """
    if verbose:
        print(f"--- Глубокое сканирование матча {game_id} ---")
    
    # 1. Загружаем данные о матче
    r_json = fetch_game_data(game_id)
    if r_json is None:
        return None
    
    # 2. Извлекаем события
    events, starts, team1_name, team2_name = extract_events(r_json, game_id)
    
    if not events:
        print("[!] События не найдены. Возможно, ход игры для этого матча не записывали.")
        return None
    
    # 3. Обрабатываем события набора очков
    chart_data = process_score_events(events, starts)
    if chart_data is None:
        print("[!] Событий набора очков не найдено.")
        return None
    
    # 4. Создаём графики
    progression_file = f"match_{game_id}_progression.png"
    difference_file = f"match_{game_id}_difference_solid.png"
    
    if verbose:
        print(f"[i] Рисую графики для {team1_name} и {team2_name}...")
    
    create_progression_chart(game_id, chart_data, team1_name, team2_name, progression_file)
    create_lead_chart(game_id, chart_data, team1_name, team2_name, difference_file)
    
    if verbose:
        print(f"--- УСПЕХ! Графики сохранены: {progression_file}, {difference_file} ---")
    
    return progression_file, difference_file


def create_game_charts(game_id: str) -> None:
    """
    Устаревшая функция-обёртка для обратной совместимости.
    Используйте build_game_charts() вместо неё.
    """
    build_game_charts(game_id, verbose=True)


if __name__ == "__main__":
    game_to_track = sys.argv[1] if len(sys.argv) > 1 else "1016420"
    build_game_charts(game_to_track)