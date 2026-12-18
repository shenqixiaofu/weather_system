from collections import Counter
from datetime import datetime

import numpy as np
import pandas as pd
from flask import Blueprint, current_app, jsonify, render_template, request
from sqlalchemy import or_

from extensions import db, predictor
from models.cleaned_models import CleanedHistoricalWeather
from spider.province_data import province_data
from utils.weather_predictor import WeatherPredictor

analysis_bp = Blueprint('analysis', __name__)

WEATHER_KEYWORDS_MAP = {
    "晴": ["阳光明媚", "万里无云", "蓝天", "好天气", "温暖", "干燥", "晴朗"],
    "多云": ["云彩", "天空云量多", "有时有阳光", "阴晴不定", "云层"],
    "阴": ["阴天", "天色昏暗", "无阳光", "云层密布", "灰蒙蒙"],
    "小雨": ["毛毛雨", "细雨", "零星降水", "阵雨", "潮湿", "雨滴", "湿润", "雨具"],
    "中雨": ["雨水", "持续降雨", "雨量适中", "路面湿滑", "雨天"],
    "大雨": ["倾盆大雨", "暴雨", "雨势强劲", "积水", "雨幕", "洪水风险"],
    "雷阵雨": ["雷电", "闪电", "雷鸣", "阵性降水", "强对流", "夏季午后", "雷雨"],
    "雨夹雪": ["湿雪", "雨雪混合", "泥泞", "冻雨", "冰冷"],
    "小雪": ["雪花", "飘雪", "轻微降雪", "寒冷"],
    "中雪": ["雪景", "降雪", "积雪", "冬天"],
    "大雪": ["鹅毛大雪", "雪量大", "银装素裹", "雪白", "暴雪"],
    "雾": ["大雾", "能见度低", "迷雾", "白茫茫", "湿气重", "行车安全"],
    "霾": ["雾霾", "空气污染", "PM2.5", "灰霾", "能见度差", "戴口罩"],
    "沙尘暴": ["沙尘", "黄沙漫天", "风沙", "空气质量差", "土味"],
    "浮尘": ["扬沙", "轻微沙尘", "风"],
    "扬沙": ["风沙", "能见度下降"],
}


@analysis_bp.route('/data_view')
def data_view():
    cities = [c[0] for c in db.session.query(CleanedHistoricalWeather.city_name).distinct().all()]
    return render_template('data_view.html', cities=cities)


@analysis_bp.route('/api/weather')
def get_weather_data():
    city = request.args.get('city')
    province = request.args.get('province')
    start = request.args.get('start')
    end = request.args.get('end')
    page = int(request.args.get('page', 1))
    size = int(request.args.get('size', 10))

    query = CleanedHistoricalWeather.query

    if city:
        city = city.strip()
        query = query.filter(CleanedHistoricalWeather.city_name.ilike(f"%{city}%"))
    elif province:
        province = province.strip()
        query = query.filter(or_(
            CleanedHistoricalWeather.city_name.like(f"{province}%"),
            CleanedHistoricalWeather.city_name.in_(province_data.get(province, []))
        ))

    if start and end:
        query = query.filter(CleanedHistoricalWeather.date.between(start, end))
    elif start:
        query = query.filter(CleanedHistoricalWeather.date >= start)
    elif end:
        query = query.filter(CleanedHistoricalWeather.date <= end)

    total = query.count()
    data = query.order_by(CleanedHistoricalWeather.date.desc()) \
        .offset((page - 1) * size) \
        .limit(size) \
        .all()

    return jsonify({
        'data': [{
            'city_name': item.city_name,
            'date': item.date.strftime('%Y-%m-%d'),
            'temp_max': item.temp_max,
            'temp_min': item.temp_min,
            'weather': item.weather
        } for item in data],
        'total': total
    })


@analysis_bp.route('/prediction_view')
def prediction_view():
    """显示预测视图页面"""
    cities = [c[0] for c in db.session.query(CleanedHistoricalWeather.city_name).distinct().all()]
    return render_template('prediction_view.html', cities=cities)


@analysis_bp.route('/predict_weather/<city>')
def predict_weather(city):
    try:
        predictions, metrics = predictor.run_full_pipeline(city, retrain=False)

        def safe_convert(value):
            if isinstance(value, (pd.Timestamp, datetime)):
                return value.strftime('%Y-%m-%d')
            return float(value) if isinstance(value, (np.generic, float, np.float64)) else value

        formatted_results = {
            'dates': [safe_convert(d) for d in predictions['date'].tolist()],
            'temp_max': [safe_convert(t) for t in predictions['temp_max'].tolist()],
            'temp_min': [safe_convert(t) for t in predictions['temp_min'].tolist()]
        }
        return jsonify({
            'status': 'success',
            'predictions': formatted_results,
            'accuracy': metrics
        })
    except Exception as e:
        current_app.logger.error(f"预测失败: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500


@analysis_bp.route('/weather_wordcloud/<city>')
def get_weather_wordcloud(city):
    try:
        weather_data = CleanedHistoricalWeather.query.filter(
            CleanedHistoricalWeather.city_name == city
        ).order_by(CleanedHistoricalWeather.date.desc()).all()

        if not weather_data:
            return jsonify({'status': 'success', 'data': [], 'total_days': 0, 'message': '未找到该城市的历史天气数据'})

        wordcloud_counter = Counter()
        for record in weather_data:
            if record.weather:
                conditions = record.weather.replace('转', '、').split('、')
                for condition in conditions:
                    condition = condition.strip()
                    if condition:
                        wordcloud_counter[condition] += 1
                        for keyword in WEATHER_KEYWORDS_MAP.get(condition, []):
                            wordcloud_counter[keyword] += 1

            if record.wind_dir:
                wind_direction = record.wind_dir.strip()
                if wind_direction:
                    wordcloud_counter[wind_direction] += 1

        min_frequency = 2
        filtered_word_freq = {word: freq for word, freq in wordcloud_counter.items() if freq >= min_frequency}
        wordcloud_data = [{'name': word, 'value': freq} for word, freq in filtered_word_freq.items()]
        wordcloud_data.sort(key=lambda x: x['value'], reverse=True)
        wordcloud_data = wordcloud_data[:150]

        print(f"为 {city} 生成词云，源数据 {len(weather_data)} 条, 处理后词语 {len(wordcloud_data)} 个")

        return jsonify({
            'status': 'success',
            'data': wordcloud_data,
            'total_days': len(weather_data)
        })

    except Exception as e:
        print(f"生成 {city} 词云时出错: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': f'生成天气词云时出错: {str(e)}'
        }), 500


@analysis_bp.route('/compare')
def compare_page():
    return render_template('compare.html')


@analysis_bp.route('/api/weather/compare', methods=['GET'])
def compare_weather_data():
    """对比多个城市或时间段的天气数据"""
    cities = request.args.getlist('city')
    start = request.args.get('start')
    end = request.args.get('end')
    metrics = request.args.get('metrics', 'temp_max,temp_min')

    if not cities:
        return jsonify({'status': 'error', 'message': '至少需要选择一个城市'}), 400

    results = {}
    for city in cities:
        query = CleanedHistoricalWeather.query.filter(
            CleanedHistoricalWeather.city_name.ilike(f"%{city}%")
        )
        if start and end:
            query = query.filter(CleanedHistoricalWeather.date.between(start, end))

        data = query.order_by(CleanedHistoricalWeather.date.asc()).all()
        results[city] = [{
            'date': item.date.strftime('%Y-%m-%d'),
            'temp_max': item.temp_max,
            'temp_min': item.temp_min,
            'weather': item.weather
        } for item in data]

    return jsonify({
        'status': 'success',
        'data': results,
        'metrics': metrics.split(',')
    })


@analysis_bp.route('/weather_analysis/<city>')
def weather_analysis(city):
    """天气数据分析接口"""
    try:
        local_predictor = WeatherPredictor()
        analysis_report = local_predictor.generate_analysis_report(city)
        return jsonify({
            'status': 'success',
            'data': analysis_report
        })
    except Exception as e:
        current_app.logger.error("分析失败: %s", str(e), exc_info=True)
        return jsonify({
            'status': 'error',
            'message': f'分析失败: {str(e)}'
        }), 500


@analysis_bp.route('/analysis_view')
def analysis_view():
    return render_template('analysis_view.html')
