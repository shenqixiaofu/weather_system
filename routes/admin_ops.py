import os
import platform
import re
import secrets
import subprocess
import sys
import uuid
from datetime import datetime, timedelta

import psutil
from flask import Blueprint, current_app, flash, jsonify, make_response, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from extensions import BACKUP_FOLDER, admin_required, crawl_tasks, db, predictor
from models.cleaned_models import CleanedHistoricalWeather
from models.systemsetting_models import SystemSetting
from models.weather_models import HourlyForecast, RegionTemperature, WeatherData, WeatherForecast
from routes.admin import clear_city_data_cache
from routes.weather import update_provinces_temperature
from spider.weather_spider import batch_crawl
from static.form.forms import AutoBackupForm, DatabaseBackupForm, EmailSettingsForm, SystemSettingsForm

admin_ops_bp = Blueprint('admin_ops', __name__)

os.makedirs(BACKUP_FOLDER, exist_ok=True)


@admin_ops_bp.route('/admin/crawl-weather/<city>')
@admin_required
def admin_crawl_weather(city):
    task_id = str(uuid.uuid4())
    crawl_tasks[task_id] = {'status': 'running', 'city': city}

    try:
        if crawl_tasks[task_id]['status'] == 'cancelled':
            return jsonify({'message': '任务已取消'}), 200

        batch_crawl(city)
        clear_city_data_cache()
        flash(f'已爬取 {city} 的天气数据（2025年1月1日至今）。', 'success')

        crawl_tasks[task_id]['status'] = 'completed'
        return jsonify({'message': '数据爬取成功'})
    except Exception as e:
        crawl_tasks[task_id]['status'] = 'failed'
        return jsonify({'message': str(e)}), 500
    finally:
        if task_id in crawl_tasks:
            del crawl_tasks[task_id]


@admin_ops_bp.route('/admin/crawl-all-cities')
@admin_required
def crawl_all_cities():
    crawl_tasks['all'] = {'status': 'running', 'city': 'all'}
    try:
        batch_crawl()
        crawl_tasks['all']['status'] = 'completed'
        return jsonify({'message': '所有城市数据爬取完成'})
    except Exception as e:
        crawl_tasks['all']['status'] = 'failed'
        return jsonify({'message': str(e)}), 500
    finally:
        if 'all' in crawl_tasks:
            del crawl_tasks['all']


@admin_ops_bp.route('/admin/cancel-crawl/<task_id>')
@admin_required
def cancel_crawl(task_id):
    if task_id in crawl_tasks:
        crawl_tasks[task_id]['status'] = 'cancelled'
        return jsonify({'message': '任务已取消'})
    return jsonify({'message': '任务不存在'}), 404


def _read_recent_logs(log_file='logs/app.log'):
    system_logs = []
    if os.path.exists(log_file):
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                system_logs = lines[-50:] if len(lines) > 50 else lines
        except UnicodeDecodeError:
            try:
                with open(log_file, 'r', encoding='gbk') as f:
                    lines = f.readlines()
                    system_logs = lines[-50:] if len(lines) > 50 else lines
            except Exception:
                system_logs = ["无法读取日志文件"]
    return ''.join(system_logs)


def _collect_system_status():
    return {
        'db_records': {
            'weather_data': db.session.query(WeatherData).count(),
            'forecasts': db.session.query(WeatherForecast).count(),
            'hourly_forecasts': db.session.query(HourlyForecast).count(),
            'region_temperatures': db.session.query(RegionTemperature).count()
        },
        'trained_models': len([f for f in os.listdir('models') if f.endswith('.pkl')]),
        'system_info': {
            'python_version': sys.version,
            'platform': platform.platform(),
            'memory_usage': psutil.Process().memory_info().rss / 1024 / 1024,
            'cpu_usage': psutil.cpu_percent(interval=0.2),
            'disk_usage': psutil.disk_usage('/').percent
        }
    }


@admin_ops_bp.route('/admin/system-status')
@admin_required
def admin_system_status():
    try:
        status = _collect_system_status()
        system_logs = _read_recent_logs()
        return render_template('admin/system_status.html',
                               status=status,
                               system_logs=system_logs)
    except Exception as e:
        flash(f'获取系统状态时出错: {str(e)}', 'error')
        return redirect(url_for('admin.admin_dashboard'))


@admin_ops_bp.route('/admin/system-settings', methods=['GET', 'POST'])
@admin_required
def admin_system():
    try:
        status = _collect_system_status()
        system_logs = _read_recent_logs()
    except Exception as e:
        status = {
            'db_records': {'weather_data': 0, 'forecasts': 0, 'hourly_forecasts': 0, 'region_temperatures': 0},
            'trained_models': 0,
            'system_info': {
                'python_version': '未知',
                'platform': '未知',
                'memory_usage': 0,
                'cpu_usage': 0,
                'disk_usage': 0
            }
        }
        system_logs = [f"获取系统状态时出错: {str(e)}"]

    settings = SystemSetting.query.first()
    if not settings:
        settings = SystemSetting()
        db.session.add(settings)
        db.session.commit()

    system_form = SystemSettingsForm(obj=settings)
    email_form = EmailSettingsForm(obj=settings)
    backup_form = DatabaseBackupForm()
    auto_backup_form = AutoBackupForm(obj=settings)

    backup_folder = current_app.config.get('BACKUP_FOLDER', 'backups')
    backup_path = os.path.join(current_app.root_path, backup_folder)
    backups = []
    if os.path.exists(backup_path):
        backups = [f for f in os.listdir(backup_path) if f.endswith('.sql')]
        backups.sort(key=lambda x: os.path.getmtime(os.path.join(backup_path, x)), reverse=True)

    if request.method == 'POST':
        form_type = request.form.get('form_type')

        if form_type == 'system_settings' and system_form.validate_on_submit():
            system_form.populate_obj(settings)
            if system_form.system_logo.data:
                file = system_form.system_logo.data
                filename = secure_filename(file.filename)
                logo_folder = os.path.join(current_app.static_folder, 'images', 'logos')
                os.makedirs(logo_folder, exist_ok=True)
                file.save(os.path.join(logo_folder, filename))
                settings.system_logo = filename
            db.session.commit()
            flash('系统设置已更新', 'success')
            return redirect(url_for('admin_ops.admin_system'))

        elif form_type == 'email_settings' and email_form.validate_on_submit():
            email_form.populate_obj(settings)
            db.session.commit()
            flash('邮件设置已更新', 'success')
            return redirect(url_for('admin_ops.admin_system'))

        elif form_type == 'auto_backup' and auto_backup_form.validate_on_submit():
            auto_backup_form.populate_obj(settings)
            db.session.commit()
            flash('自动备份设置已更新', 'success')
            return redirect(url_for('admin_ops.admin_system'))

    return render_template('admin/system_settings.html',
                           system_form=system_form,
                           email_form=email_form,
                           backup_form=backup_form,
                           auto_backup_form=auto_backup_form,
                           settings=settings,
                           backups=backups,
                           status=status,
                           system_logs=system_logs)


def close_all_db_connections():
    db.session.close()
    db.engine.dispose()


@admin_ops_bp.route('/admin/restore_database/<filename>', methods=['GET', 'POST'])
@admin_required
def restore_database(filename):
    close_all_db_connections()
    try:
        current_app.logger.info(f"开始恢复数据库，文件名: {filename}")

        if '../' in filename or '/' in filename:
            error_msg = '非法文件名'
            current_app.logger.error(error_msg)
            if request.method == 'POST':
                return jsonify({'type': 'error', 'message': error_msg})
            flash(error_msg, 'danger')
            return redirect(url_for('admin_ops.admin_system', _anchor="backup"))

        backup_file = os.path.join(BACKUP_FOLDER, filename)
        current_app.logger.info(f"备份文件完整路径: {backup_file}")

        if not os.path.exists(backup_file):
            error_msg = f'备份文件不存在: {backup_file}'
            current_app.logger.error(error_msg)
            if request.method == 'POST':
                return jsonify({'type': 'error', 'message': error_msg})
            flash(error_msg, 'danger')
            return redirect(url_for('admin_ops.admin_system', _anchor="backup"))

        db_user = current_app.config.get('MYSQL_USER', 'root')
        db_password = current_app.config.get('MYSQL_PASSWORD', '')
        db_name = current_app.config.get('MYSQL_DB', 'weather_system_db')
        db_host = current_app.config.get('MYSQL_HOST', 'localhost')

        current_app.logger.info(f"数据库连接信息 - 主机: {db_host}, 数据库: {db_name}, 用户: {db_user}")

        cmd = [
            'mysql',
            f'--user={db_user}',
            f'--password={db_password}',
            f'--host={db_host}',
            db_name,
            f'<{backup_file}'
        ]

        current_app.logger.info(f"执行恢复命令: {' '.join(cmd)}")
        result = subprocess.run(' '.join(cmd), shell=True, capture_output=True, text=True)

        if result.returncode == 0:
            success_msg = '数据库恢复成功!'
            current_app.logger.info(success_msg)
            if request.method == 'POST':
                return jsonify({'type': 'success', 'message': success_msg})
            flash(success_msg, 'success')
        else:
            error_message = result.stderr or '未知错误'
            error_msg = f'数据库恢复失败: {error_message}'
            current_app.logger.error(f"恢复失败 - 错误码: {result.returncode}, 错误信息: {error_message}")
            if request.method == 'POST':
                return jsonify({'type': 'error', 'message': error_msg})
            flash(error_msg, 'danger')

        return redirect(url_for('admin_ops.admin_system', _anchor="backup"))
    except Exception as e:
        error_msg = f'恢复过程中出错: {str(e)}'
        current_app.logger.error(f"恢复过程中发生异常: {str(e)}", exc_info=True)
        if request.method == 'POST':
            return jsonify({'type': 'error', 'message': error_msg})
        flash(error_msg, 'danger')
        return redirect(url_for('admin_ops.admin_system', _anchor="backup"))


@admin_ops_bp.route('/admin/list_backups')
@admin_required
def admin_list_backups():
    try:
        backup_folder = current_app.config.get('BACKUP_FOLDER', 'backups')
        backup_path = os.path.join(current_app.root_path, backup_folder)
        backups = []
        if os.path.exists(backup_path):
            backups = [f for f in os.listdir(backup_path) if f.endswith('.sql')]
            backups.sort(key=lambda x: os.path.getmtime(os.path.join(backup_path, x)), reverse=True)
        return jsonify(backups)
    except Exception as e:
        return jsonify({
            'type': 'error',
            'message': f'获取备份列表失败: {str(e)}'
        })


@admin_ops_bp.route('/admin/clear-cache')
@admin_required
def admin_clear_cache():
    try:
        current_app.logger.info('开始清除系统缓存')
        seven_days_ago = datetime.now() - timedelta(days=7)

        deleted_temps = RegionTemperature.query.filter(RegionTemperature.update_time < seven_days_ago).delete()
        db.session.commit()
        current_app.logger.info(f'已清除 {deleted_temps} 条区域温度缓存数据')

        deleted_hourly = HourlyForecast.query.filter(HourlyForecast.update_time < seven_days_ago).delete()
        deleted_daily = WeatherForecast.query.filter(WeatherForecast.update_time < seven_days_ago.date()).delete()
        db.session.commit()
        current_app.logger.info(f'已清除 {deleted_hourly} 条小时预报和 {deleted_daily} 条天气预报缓存数据')

        flash(
            f'已成功清除过期缓存数据 ({deleted_temps}条区域温度数据, {deleted_hourly}条小时预报, {deleted_daily}条天气预报)',
            'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'清除缓存失败: {str(e)}')
        flash(f'清除缓存失败: {str(e)}', 'danger')
    return redirect(url_for('admin_ops.admin_system', _anchor="status"))


@admin_ops_bp.route('/admin/update-provinces')
@admin_required
def admin_update_provinces():
    try:
        update_provinces_temperature()
        flash('省份温度数据已成功更新', 'success')
    except Exception as e:
        flash(f'更新省份数据失败: {str(e)}', 'danger')
    return redirect(url_for('admin_ops.admin_system', _anchor="status"))


@admin_ops_bp.route('/admin/retrain-model/<city>')
@admin_required
def admin_retrain_model(city):
    try:
        result = predictor.run_full_pipeline(city, retrain=True)
        if result is not None:
            flash(f'{city}的天气预测模型训练成功', 'success')
        else:
            flash(f'{city}的天气预测模型训练失败，可能数据不足', 'warning')
    except Exception as e:
        flash(f'训练模型失败: {str(e)}', 'danger')
    return redirect(url_for('admin.admin_prediction_models'))


def get_db_connection_params(db_uri):
    db_type, rest = db_uri.split("://", 1)
    if db_type == "mysql+pymysql":
        user, password_host_db = rest.split(":", 1)
        password, host_db = password_host_db.split("@", 1)
        host, database = host_db.split("/", 1)
        try:
            port, host = host.split(":")
        except ValueError:
            port = "3306"
        return host, port, user, password, database
    return None


@admin_ops_bp.route('/admin/backup', methods=['POST'])
@admin_required
def backup_database():
    close_all_db_connections()
    try:
        backup_description = request.form.get('backup_description', '').strip()
        current_app.logger.info(f'开始数据库备份，描述: {backup_description}')

        db_user = current_app.config.get('MYSQL_USER', 'root')
        db_password = current_app.config.get('MYSQL_PASSWORD', '')
        db_name = current_app.config.get('MYSQL_DB', 'weather_system_db')
        db_host = current_app.config.get('MYSQL_HOST', 'localhost')

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if backup_description:
            backup_description = re.sub(r'[\\/:*?"<>|]', '_', backup_description)
            backup_description = backup_description.replace(' ', '_')
            filename = f"backup_weather_system_db_{timestamp}_{backup_description}.sql"
        else:
            filename = f"backup_weather_system_db_{timestamp}_{secrets.token_hex(4)}.sql"

        backup_file = os.path.join(BACKUP_FOLDER, filename)

        cmd = [
            'mysqldump',
            f'--user={db_user}',
            f'--password={db_password}',
            f'--host={db_host}',
            '--single-transaction',
            '--quick',
            '--lock-tables=false',
            db_name,
            f'> {backup_file}'
        ]

        result = subprocess.run(' '.join(cmd), shell=True, capture_output=True, text=True)

        if result.returncode == 0:
            current_app.logger.info(f'数据库备份成功: {filename}')
            return jsonify({
                'type': 'success',
                'message': f'数据库备份成功: {filename}'
            })
        else:
            error_message = result.stderr or '未知错误'
            current_app.logger.error(f'数据库备份失败: {error_message}')
            return jsonify({
                'type': 'error',
                'message': f'数据库备份失败: {error_message}'
            })
    except Exception as e:
        current_app.logger.error(f'备份过程中出错: {str(e)}', exc_info=True)
        return jsonify({
            'type': 'error',
            'message': f'备份过程中出错: {str(e)}'
        })


def perform_auto_backup():
    with current_app.app_context():
        settings = SystemSetting.query.first()
        if settings and settings.auto_backup_enabled:
            try:
                backup_folder = current_app.config.get('BACKUP_FOLDER', 'backups')
                backup_path = os.path.join(current_app.root_path, backup_folder)
                os.makedirs(backup_path, exist_ok=True)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_file = f"auto_backup_weather_system_db_{timestamp}_{secrets.token_hex(4)}.sql"
                full_backup_path = os.path.join(backup_path, backup_file)

                db_uri = current_app.config['SQLALCHEMY_DATABASE_URI']
                db_params = get_db_connection_params(db_uri)
                if db_params:
                    host, port, user, password, database = db_params
                    command = [
                        "mysqldump",
                        "-h", host,
                        "-P", port,
                        "-u", user,
                        f"-p{password}",
                        database
                    ]
                    with open(full_backup_path, 'w', encoding='utf-8') as f:
                        result = subprocess.run(command, stdout=f, stderr=subprocess.PIPE, text=True)

                    if result.returncode != 0:
                        print(f"自动备份失败: {result.stderr}")
                    else:
                        print(f"自动备份成功: {backup_file}")
                else:
                    print("自动备份失败: 仅支持 MySQL")

            except subprocess.SubprocessError as e:
                print(f"自动备份失败: {e}")
            except OSError as e:
                print(f"自动备份创建目录失败: {e}")


@admin_ops_bp.route('/admin/generate-report')
@admin_required
def admin_generate_report():
    try:
        current_time = datetime.now()
        weather_data_count = db.session.query(CleanedHistoricalWeather).count()
        city_count = db.session.query(CleanedHistoricalWeather.city_name).distinct().count()
        region_count = db.session.query(RegionTemperature).count()
        model_count = len([f for f in os.listdir(predictor.model_path) if f.endswith('.joblib')]) if os.path.exists(predictor.model_path) else 0

        recent_weather = CleanedHistoricalWeather.query.order_by(CleanedHistoricalWeather.date.desc()).limit(10).all()
        recent_forecast = WeatherForecast.query.order_by(WeatherForecast.fx_date.desc()).limit(10).all()

        status = {
            'db_records': {
                'weather_data': weather_data_count,
                'forecasts': WeatherForecast.query.count(),
                'hourly_forecasts': HourlyForecast.query.count(),
                'region_temperatures': region_count
            },
            'trained_models': model_count
        }

        report_content = f"""天气系统状态报告
生成时间: {current_time.strftime('%Y-%m-%d %H:%M:%S')}
{'=' * 50}

系统概况:
- 总天气数据记录: {weather_data_count}
- 覆盖城市数量: {city_count}
- 区域温度记录: {region_count}
- 训练模型数量: {model_count}

数据库记录统计:
- 天气数据: {status['db_records']['weather_data']}
- 天气预报: {status['db_records']['forecasts']}
- 小时预报: {status['db_records']['hourly_forecasts']}
- 区域温度: {status['db_records']['region_temperatures']}

最近天气记录:
{'=' * 50}"""

        for weather in recent_weather:
            report_content += f"""
日期: {weather.date}
城市: {weather.city_name}
最高温度: {weather.temp_max}°C
最低温度: {weather.temp_min}°C
天气: {weather.weather}
风向: {weather.wind_dir}
{'- ' * 25}"""

        report_content += f"""
\n最近天气预报:
{'=' * 50}"""

        for forecast in recent_forecast:
            report_content += f"""
预报日期: {forecast.fx_date}
城市: {forecast.city}
最高温度: {forecast.temp_max}°C
最低温度: {forecast.temp_min}°C
天气: {forecast.text_day}
风力等级: {forecast.wind_scale}
{'- ' * 25}"""

        filename = f"weather_system_report_{current_time.strftime('%Y%m%d_%H%M%S')}.txt"
        response = make_response(report_content)
        response.headers['Content-Type'] = 'text/plain; charset=utf-8'
        response.headers['Content-Disposition'] = f'attachment; filename={filename}'
        return response

    except Exception as e:
        flash(f'生成报告时发生错误：{str(e)}', 'error')
        return redirect(url_for('admin.admin_dashboard'))
