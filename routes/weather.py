import math
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user

from extensions import db, record_activity, record_search
from models.cleaned_models import CleanedHistoricalWeather
from models.feedback_models import Feedback
from models.weather_models import HourlyForecast, RegionTemperature, WeatherData, WeatherForecast
from utils import weather_province_api
from utils.weather_api import (
    fetch_weather_forecast,
    get_current_weather_data,
    get_hourly_forecast,
    get_location_id,
    reverse_geocode_api,
)
from utils.weather_province_api import fetch_all_provinces_weather

weather_bp = Blueprint('weather', __name__)


@weather_bp.route('/')
def index():
    user_theme = request.cookies.get('user_theme', 'light')
    default_city_data = None
    default_city_name = None

    if current_user.is_authenticated and current_user.default_city:
        default_city_name = current_user.default_city
        try:
            location_id, city_cn = get_location_id(default_city_name)
            if location_id and city_cn:
                current_weather = get_current_weather_data(default_city_name)
                hourly_data = get_hourly_forecast(default_city_name)
                forecast_data = fetch_weather_forecast(default_city_name)
                default_city_data = {
                    'current_weather': current_weather,
                    'hourly_data': hourly_data,
                    'forecast_data': forecast_data,
                    'city_cn': city_cn
                }
        except Exception as e:
            db.session.rollback()
            print(f"Error fetching default city data: {e}")

    return render_template('index.html', user_theme=user_theme,
                           default_city=default_city_name,
                           default_city_data=default_city_data)


@weather_bp.route('/get_weather/<city>')
def fetch_weather(city):
    if city == "None":
        return jsonify({'status': 'error', 'message': '城市名称无效'}), 400
    try:
        location_id, city_cn = get_location_id(city)
        if not location_id or not city_cn:
            return jsonify({'status': 'error', 'message': '城市不存在'})

        current_weather = get_current_weather_data(city)
        hourly_data = get_hourly_forecast(city)
        forecast_data = fetch_weather_forecast(city)

        if hourly_data:
            HourlyForecast.query.filter_by(city=city_cn).delete()
            for hour in hourly_data:
                record = HourlyForecast(city=city_cn, **hour)
                db.session.add(record)
        if forecast_data:
            WeatherForecast.query.filter_by(city=city_cn).delete()
            for day_data in forecast_data:
                forecast = WeatherForecast(city=city_cn, **day_data)
                db.session.add(forecast)
        if current_weather:
            WeatherData.query.filter_by(city=city_cn).delete()
            weather_record = WeatherData(**current_weather)
            db.session.add(weather_record)
        db.session.commit()

        return jsonify({'status': 'success', 'city_cn': city_cn})

    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)})


def _build_hourly_response(records):
    response_data = {
        'times': [r.fx_time.strftime('%H:%M') for r in records],
        'temps': [float(r.temp) for r in records],
        'humidity': [float(r.humidity) for r in records],
        'wind_speed': [float(r.wind_speed) for r in records],
        'wind_dir': [r.wind_dir for r in records],
        'text': [r.text for r in records],
        'icon': [r.icon for r in records],
        'precip': [float(r.precip) for r in records]
    }
    if all(r.pop is not None for r in records):
        response_data['pop'] = [float(r.pop) if r.pop is not None else 0 for r in records]
    if all(r.pressure is not None for r in records):
        response_data['pressure'] = [float(r.pressure) if r.pressure is not None else 0 for r in records]
    if all(r.cloud is not None for r in records):
        response_data['cloud'] = [float(r.cloud) if r.cloud is not None else 0 for r in records]
    if records and hasattr(records[0], 'update_time'):
        response_data['updated_at'] = records[0].update_time.strftime('%Y-%m-%d %H:%M:%S')
    return response_data


@weather_bp.route('/hourly_data/<city>')
def get_hourly_weather(city):
    """获取存储的24小时数据, 优先从数据库读取"""
    try:
        print(f"接收到城市 {city} 的小时天气数据请求")
        records = HourlyForecast.query.filter_by(city=city).order_by(HourlyForecast.fx_time).limit(24).all()

        if records:
            most_recent_update = records[0].update_time if records else None
            if most_recent_update and (datetime.now() - most_recent_update) < timedelta(hours=1):
                print(f"从数据库获取城市 {city} 的小时天气数据")
                response_data = _build_hourly_response(records)
                print("成功构建响应数据")
                return jsonify(response_data)

        print(f"未找到城市 {city} 的最新小时数据，正在从API获取")
        hourly_data = get_hourly_forecast(city)

        if hourly_data:
            records = HourlyForecast.query.filter_by(city=city).order_by(HourlyForecast.fx_time).limit(24).all()
            response_data = _build_hourly_response(records)
            print("成功构建响应数据")
            return jsonify(response_data)
        else:
            return jsonify({"error": "未找到该城市的小时预报数据"}), 404

    except Exception as e:
        import traceback
        error_msg = f"获取小时数据时出错: {str(e)}\n{traceback.format_exc()}"
        print(error_msg)
        return jsonify({"error": error_msg}), 500


@weather_bp.route('/weekly_data/<city>')
def get_weather_forecast(city):
    forecasts = WeatherForecast.query.filter_by(city=city).order_by(WeatherForecast.fx_date).limit(7).all()

    if forecasts:
        most_recent_update = forecasts[0].update_time
        if (datetime.now() - most_recent_update) < timedelta(hours=1):
            if current_user.is_authenticated:
                record_activity(
                    activity_type="view",
                    description=f"查看了{city}的周预报",
                    icon="fa-calendar",
                    related_data="未来7天预报(来自缓存)"
                )
            return jsonify({
                'dates': [f.fx_date.strftime('%m/%d') for f in forecasts],
                'temp_max': [f.temp_max for f in forecasts],
                'temp_min': [f.temp_min for f in forecasts],
                'icons': [f.icon_day for f in forecasts],
                'texts': [f.text_day for f in forecasts],
                'wind_scale': [f.wind_scale for f in forecasts],
                'humidity': [f.humidity for f in forecasts],
                'precip': [f.precip for f in forecasts]
            })

    forecast_data = fetch_weather_forecast(city)
    if forecast_data:
        forecasts = WeatherForecast.query.filter_by(city=city).order_by(WeatherForecast.fx_date).limit(7).all()
        if current_user.is_authenticated:
            record_activity(
                activity_type="view",
                description=f"查看了{city}的周预报",
                icon="fa-calendar",
                related_data="未来7天预报"
            )
        return jsonify({
            'dates': [f.fx_date.strftime('%m/%d') for f in forecasts],
            'temp_max': [f.temp_max for f in forecasts],
            'temp_min': [f.temp_min for f in forecasts],
            'icons': [f.icon_day for f in forecasts],
            'texts': [f.text_day for f in forecasts],
            'wind_scale': [f.wind_scale for f in forecasts],
            'humidity': [f.humidity for f in forecasts],
            'precip': [f.precip for f in forecasts]
        })
    else:
        return jsonify({'status': 'error', 'message': '无法获取天气预报数据'}), 500


def _serialize_weather_record(record):
    return {
        'temp': [record.temp],
        'humidity': [record.humidity],
        'wind_speed': [record.wind_speed],
        'feels_like': [record.feels_like],
        'wind_dir': [record.wind_dir],
        'wind_scale': [record.wind_scale],
        'precip': [record.precip],
        'pressure': [record.pressure],
        'vis': [record.vis],
        'cloud': [record.cloud if hasattr(record, 'cloud') else None],
        'dew': [record.dew if hasattr(record, 'dew') else None],
        'text': [record.text if hasattr(record, 'text') else '--'],
        'icon': [record.icon if hasattr(record, 'icon') else None]
    }


@weather_bp.route('/weather_data/<city>')
def get_weather_records(city):
    record = WeatherData.query.filter_by(city=city).order_by(WeatherData.obs_time.desc()).first()

    if record and (datetime.now() - record.update_time) < timedelta(hours=1):
        if current_user.is_authenticated:
            record_activity(
                activity_type="view",
                description=f"查询了{city}的天气",
                icon="fa-cloud",
                related_data="获取最新天气数据（来自缓存）"
            )
        return jsonify(_serialize_weather_record(record))

    current_weather = get_current_weather_data(city)
    if current_weather:
        record = WeatherData.query.filter_by(city=city).order_by(WeatherData.obs_time.desc()).first()
        if current_user.is_authenticated:
            record_activity(
                activity_type="view",
                description=f"查询了{city}的天气",
                icon="fa-cloud",
                related_data="获取最新天气数据"
            )
        return jsonify(_serialize_weather_record(record))
    else:
        return jsonify({
            'temp': [],
            'humidity': [],
            'wind_speed': [],
            'text': []
        })


@weather_bp.route('/monthly_temp/<city>')
def get_monthly_temp(city):
    today = datetime.now()
    thirty_days_ago = today - timedelta(days=30)

    print(f"查询城市: {city}")
    print(f"查询时间范围: {thirty_days_ago} 到 {today}")

    recent_data = CleanedHistoricalWeather.query.filter(
        CleanedHistoricalWeather.city_name.ilike(f'%{city}%'),
        CleanedHistoricalWeather.date >= thirty_days_ago,
        CleanedHistoricalWeather.date <= today
    ).order_by(CleanedHistoricalWeather.date).all()

    print(f"查询到过去30天的数据条数: {len(recent_data)}")
    if recent_data:
        print(f"数据日期范围: {recent_data[0].date} 到 {recent_data[-1].date}")

    if len(recent_data) < 30:
        print(f"数据不足30条，需要补充 {30 - len(recent_data)} 条更早的数据")
        earlier_data = CleanedHistoricalWeather.query.filter(
            CleanedHistoricalWeather.city_name.ilike(f'%{city}%'),
            CleanedHistoricalWeather.date < thirty_days_ago
        ).order_by(CleanedHistoricalWeather.date.desc()).limit(30 - len(recent_data)).all()
        earlier_data.reverse()
        historical_data = earlier_data + recent_data
        print(f"补充后总数据条数: {len(historical_data)}")
        if historical_data:
            print(f"最终数据日期范围: {historical_data[0].date} 到 {historical_data[-1].date}")
    else:
        historical_data = recent_data

    if not historical_data:
        print("未找到任何数据")
        return jsonify({
            'success': False,
            'message': 'No data available'
        }), 404

    dates = [record.date.strftime('%Y-%m-%d') for record in historical_data]
    temp_max = [record.temp_max for record in historical_data]
    temp_min = [record.temp_min for record in historical_data]

    print(f"最终返回的数据条数: {len(dates)}")
    print(f"日期列表: {dates}")

    return jsonify({
        'success': True,
        'data': {
            'dates': dates,
            'temp_max': temp_max,
            'temp_min': temp_min
        }
    })


@weather_bp.route('/weather_distribution/<city>')
def get_weather_distribution(city):
    try:
        records = WeatherData.query.filter_by(city=city) \
            .order_by(WeatherData.obs_time.desc()) \
            .limit(30) \
            .all()

        if not records:
            return jsonify({
                'success': False,
                'message': '未找到该城市的天气数据'
            }), 404

        weather_counts = {}
        for record in records:
            weather = record.text
            weather_counts[weather] = weather_counts.get(weather, 0) + 1

        distribution_data = [
            {'name': weather, 'value': count}
            for weather, count in weather_counts.items()
        ]

        return jsonify({
            'success': True,
            'data': distribution_data
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'获取天气分布数据失败: {str(e)}'
        }), 500


def visibility_to_score(visibility):
    if visibility <= 100:
        score = 5
    elif visibility <= 500:
        score = 10 + (visibility - 100) / (500 - 100) * 10
    elif visibility <= 1000:
        score = 20 + (visibility - 500) / (1000 - 500) * 10
    elif visibility <= 2000:
        score = 30 + (visibility - 1000) / (2000 - 1000) * 20
    elif visibility <= 5000:
        score = 50 + (visibility - 2000) / (5000 - 2000) * 20
    elif visibility <= 10000:
        score = 70 + (visibility - 5000) / (10000 - 5000) * 20
    else:
        score = 90 + (visibility - 10000) / (30000 - 10000) * 10
        score = min(100, score)
    return int(score)


@weather_bp.route('/radar_data/<city>')
def get_radar_data(city):
    def calculate_comfort(temp, humidity, wind_speed):
        if temp <= 10:
            apparent_temp = 13.12 + 0.6215 * temp - 11.37 * (wind_speed ** 0.16) + 0.3965 * temp * (
                wind_speed ** 0.16)
        elif temp >= 26 and humidity >= 40:
            apparent_temp = -8.784695 + 1.61139411 * temp + 2.338549 * humidity - 0.14611605 * temp * humidity \
                            - 0.012308094 * temp ** 2 - 0.016424828 * humidity ** 2 + 0.002211732 * temp ** 2 * humidity \
                            + 0.00072546 * temp * humidity ** 2 - 0.000003582 * temp ** 2 * humidity ** 2
        else:
            apparent_temp = 1.04 * temp + 0.2 * (
                6.105 * math.exp(17.27 * temp / (237.7 + temp)) * humidity / 100) - 0.65 * wind_speed - 2.7

        if apparent_temp < 12:
            score = 10 + (apparent_temp - 5) * 2
        elif apparent_temp < 18:
            score = 30 + (apparent_temp - 12) * 3
        elif apparent_temp < 26:
            score = 50 + (apparent_temp - 18) * 5
        elif apparent_temp < 30:
            score = 90 + (apparent_temp - 26) * 2.5
        else:
            score = 100 - (apparent_temp - 30) * 3

        return int(max(10, min(100, score)))

    def estimate_visibility(humidity, cloud, wind_speed):
        humidity_effect = 8000 * (1 - (humidity / 100)) ** 2
        cloud_effect = 5000 * (1 - (cloud / 100))
        wind_effect = 500 * (wind_speed / (wind_speed + 2))
        visibility = humidity_effect + cloud_effect + wind_effect
        return int(max(100, min(12000, visibility)))

    def get_radar_data_from_record(record):
        temp = record.temp if record.temp is not None else 20
        humidity = record.humidity if record.humidity is not None else 50
        wind_speed = record.wind_speed if record.wind_speed is not None else 5
        cloud = record.cloud if record.cloud is not None else 20

        visibility = estimate_visibility(humidity, cloud, wind_speed)
        vis_score = visibility_to_score(visibility)
        comfort = calculate_comfort(temp, humidity, wind_speed)
        radar_data = [temp, humidity, wind_speed, vis_score, comfort]
        indicator_names = ['温度', '湿度', '风速', '能见度', '舒适度']
        return radar_data, indicator_names

    def fetch_data_from_db(target_city):
        record = WeatherData.query.filter_by(city=target_city).order_by(WeatherData.obs_time.desc()).first()
        if record and (datetime.now() - record.update_time) < timedelta(hours=1):
            return record
        return HourlyForecast.query.filter_by(city=target_city).order_by(HourlyForecast.fx_time.desc()).first()

    record = fetch_data_from_db(city)
    if record:
        radar_data, indicator_names = get_radar_data_from_record(record)
        return jsonify({'status': 'success', 'data': radar_data, 'indicators': indicator_names})

    return jsonify({'status': 'error', 'message': 'No data available'}), 404


@weather_bp.route('/cleaned_historical_weather/<city>')
def get_cleaned_historical_weather(city):
    thirty_days_ago = datetime.now().date() - timedelta(days=30)
    recent_data = CleanedHistoricalWeather.query.filter(
        CleanedHistoricalWeather.city_name == city,
        CleanedHistoricalWeather.date >= thirty_days_ago
    ).order_by(CleanedHistoricalWeather.date.desc()).all()

    if len(recent_data) < 30:
        extra_needed = 30 - len(recent_data)
        extra_data = CleanedHistoricalWeather.query.filter(
            CleanedHistoricalWeather.city_name == city,
            CleanedHistoricalWeather.date < thirty_days_ago
        ).order_by(CleanedHistoricalWeather.date.desc()).limit(extra_needed).all()
        historical_data = recent_data + extra_data
    else:
        historical_data = recent_data

    historical_data = sorted(historical_data, key=lambda r: r.date)

    result = [{
        'date': record.date.strftime('%Y-%m-%d'),
        'temp_max': record.temp_max,
        'temp_min': record.temp_min,
        'text': record.weather,
        'wind_dir': record.wind_dir
    } for record in historical_data]
    return jsonify({'status': 'success', 'data': result})


@weather_bp.route('/record_search_activity', methods=['POST'])
def record_search_activity():
    if current_user.is_authenticated:
        try:
            data = request.json
            city = data.get('city', '')
            record_activity(
                activity_type="search",
                description="搜索城市天气",
                icon="fa-search",
                related_data=f"城市: {city}"
            )
            record_search(city)
            return jsonify({'status': 'success'})
        except Exception as e:
            return jsonify({'status': 'error', 'message': str(e)}), 500
    else:
        return jsonify({'status': 'error', 'message': '用户未登录'}), 403


def is_float(value):
    try:
        float(value)
        return True
    except ValueError:
        return False


@weather_bp.route('/reverse_geocode/<lat>/<lng>')
def reverse_geocode(lat, lng):
    try:
        if not is_float(lat) or not is_float(lng):
            return jsonify({'status': 'error', 'message': '无效的坐标参数'})

        result = reverse_geocode_api(float(lat), float(lng))
        if result['status'] == 'success':
            return jsonify({
                'status': 'success',
                'city': result['city']
            })
        return jsonify(result)

    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': f"服务器错误: {str(e)}"
        })


@weather_bp.route('/china_map')
def china_map():
    return render_template('ChinaMap.html')


@weather_bp.route('/get_provinces_temp')
def get_provinces_temp():
    cached_data = RegionTemperature.query.filter(
        RegionTemperature.level == 'province',
        RegionTemperature.update_time >= datetime.now() - timedelta(hours=12)
    ).all()

    if len(cached_data) >= len(weather_province_api.PROVINCE_NAMES):
        formatted_data = [{
            "name": p.name,
            "value": p.temp_avg,
            "temp_max": p.temp_max,
            "temp_min": p.temp_min
        } for p in cached_data]
        return jsonify(formatted_data)

    if current_user.is_authenticated:
        record_activity(
            activity_type="view",
            description="查看了中国气温分布图",
            icon="fa-map",
            related_data="全国温度分布概览"
        )

    return fetch_and_cache_provinces_data()


def fetch_and_cache_provinces_data():
    """调用API获取并更新缓存"""
    provinces = weather_province_api.fetch_all_provinces_weather()
    formatted_data = []
    for p in provinces:
        record = RegionTemperature.query.filter_by(name=p["name"]).first()
        if not record:
            record = RegionTemperature(name=p["name"], level='province')

        record.temp_avg = p["temp_avg"]
        record.temp_max = p["temp_max"]
        record.temp_min = p["temp_min"]
        record.update_time = datetime.now()
        db.session.add(record)

        formatted_data.append({
            "name": p["name"],
            "value": p["temp_avg"],
            "temp_max": p["temp_max"],
            "temp_min": p["temp_min"]
        })

    try:
        db.session.commit()
        return jsonify(formatted_data)
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


def _save_provinces_temperature():
    provinces = fetch_all_provinces_weather()
    for p in provinces:
        record = RegionTemperature.query.filter_by(name=p['name']).first()
        if not record:
            record = RegionTemperature(
                name=p['name'],
                level='province',
                temp_avg=p['temp_avg'],
                temp_max=p['temp_max'],
                temp_min=p['temp_min']
            )
        else:
            record.temp_avg = p['temp_avg']
            record.temp_max = p['temp_max']
            record.temp_min = p['temp_min']
            record.update_time = datetime.now()
        db.session.add(record)
    db.session.commit()
    print(f"成功更新 {len(provinces)} 个省份温度数据")


def update_provinces_temperature(app=None):
    """更新省份温度数据，支持在后台调度器或请求上下文中调用"""
    try:
        if app is not None:
            with app.app_context():
                _save_provinces_temperature()
        else:
            _save_provinces_temperature()
    except Exception as e:
        db.session.rollback()
        print(f"更新失败: {str(e)}")


@weather_bp.route('/feedback')
def feedback():
    return render_template('feedback.html')


@weather_bp.route('/submit_feedback', methods=['POST'])
def submit_feedback():
    data = request.get_json()
    try:
        new_feedback = Feedback(
            type=data['type'],
            content=data['content'],
            contact=data.get('contact'),
            user_id=current_user.id if current_user.is_authenticated else None,
            timestamp=datetime.now()
        )
        db.session.add(new_feedback)
        db.session.commit()

        if current_user.is_authenticated:
            record_activity(
                activity_type="feedback",
                description="提交了反馈",
                icon="fa-comment",
                related_data=f"反馈类型: {data['type']}"
            )

        return jsonify({'status': 'success', 'message': '反馈提交成功！感谢您的支持'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
