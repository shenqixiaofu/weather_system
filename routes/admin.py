import math
import os
import time
from datetime import datetime

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.utils import secure_filename

import extensions
from extensions import CACHE_TIMEOUT, admin_required, db, predictor
from models.cleaned_models import CleanedHistoricalWeather
from models.feedback_models import Feedback
from models.user_models import User
from models.weather_models import RegionTemperature, WeatherForecast

admin_bp = Blueprint('admin', __name__)


@admin_bp.route('/upgrade_to_admin', methods=['POST'])
@login_required
def upgrade_to_admin():
    invite_code = request.form.get('invite_code')
    if invite_code == 'fumo666':
        current_user.is_admin = True
        db.session.commit()
        return jsonify({'success': True, 'message': '恭喜您，已成功升级为管理员！'})
    else:
        return jsonify({'success': False, 'message': '不玩富摩也配当管理吗？'})


@admin_bp.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin.admin_dashboard'))
        else:
            return redirect(url_for('weather.index'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password) and user.is_admin:
            login_user(user)
            next_page = request.args.get('next')
            flash('管理员登录成功', 'success')
            return redirect(next_page or url_for('admin.admin_dashboard'))
        else:
            flash('用户名、密码错误或非管理员', 'danger')

    return render_template('admin/login.html')


@admin_bp.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    flash('已退出管理员账号', 'success')
    return redirect(url_for('admin.admin_login'))


@admin_bp.route('/admin')
@admin_bp.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    print(f"Current session in dashboard: {session}")

    weather_data_count = db.session.query(CleanedHistoricalWeather).count()
    city_count = db.session.query(CleanedHistoricalWeather.city_name).distinct().count()
    region_count = db.session.query(RegionTemperature).count()

    model_path = predictor.model_path
    model_count = len([f for f in os.listdir(model_path) if f.endswith('.joblib')]) if os.path.exists(model_path) else 0

    recent_weather = CleanedHistoricalWeather.query.order_by(CleanedHistoricalWeather.date.desc()).limit(5).all()
    recent_forecast = WeatherForecast.query.order_by(WeatherForecast.fx_date.desc()).limit(5).all()

    return render_template('admin/dashboard.html',
                           weather_data_count=weather_data_count,
                           city_count=city_count,
                           region_count=region_count,
                           model_count=model_count,
                           recent_weather=recent_weather,
                           recent_forecast=recent_forecast)


@admin_bp.route('/admin/weather-data')
@admin_required
def admin_weather_data():
    city = request.args.get('city', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')
    page = request.args.get('page', 1, type=int)
    per_page = 20

    query = CleanedHistoricalWeather.query

    if city:
        query = query.filter(CleanedHistoricalWeather.city_name.ilike(f'%{city}%'))
    if start_date:
        query = query.filter(CleanedHistoricalWeather.date >= start_date)
    if end_date:
        query = query.filter(CleanedHistoricalWeather.date <= end_date)

    total_count = query.count()
    total_pages = (total_count + per_page - 1) // per_page

    weather_data = query.order_by(CleanedHistoricalWeather.date.desc()) \
        .offset((page - 1) * per_page) \
        .limit(per_page) \
        .all()

    return render_template('admin/weather_data.html',
                           weather_data=weather_data,
                           page=page,
                           total_pages=total_pages)


@admin_bp.route('/admin/add-weather-data', methods=['POST'])
@admin_required
def admin_add_weather_data():
    try:
        city_name = request.form.get('city_name')
        date_str = request.form.get('date')
        temp_max = request.form.get('temp_max', type=float)
        temp_min = request.form.get('temp_min', type=float)
        weather = request.form.get('weather')
        wind_dir = request.form.get('wind_dir')

        date = datetime.strptime(date_str, '%Y-%m-%d').date()
        existing_record = CleanedHistoricalWeather.query.filter_by(
            city_name=city_name,
            date=date
        ).first()

        if existing_record:
            flash(f'该城市在{date_str}已有天气数据记录，请勿重复添加', 'warning')
            return redirect(url_for('admin.admin_weather_data'))

        new_data = CleanedHistoricalWeather(
            city_name=city_name,
            date=date,
            temp_max=temp_max,
            temp_min=temp_min,
            weather=weather,
            wind_dir=wind_dir,
            year=date.year,
            month=date.month
        )

        db.session.add(new_data)
        db.session.commit()

        flash('天气数据添加成功', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'天气数据添加失败: {str(e)}', 'danger')
    return redirect(url_for('admin.admin_weather_data'))


@admin_bp.route('/admin/edit-weather-data/<int:id>', methods=['POST'])
@admin_required
def admin_edit_weather_data(id):
    try:
        data = CleanedHistoricalWeather.query.get_or_404(id)
        data.city_name = request.form.get('city_name')
        date_str = request.form.get('date')
        data.date = datetime.strptime(date_str, '%Y-%m-%d').date()
        data.temp_max = request.form.get('temp_max', type=float)
        data.temp_min = request.form.get('temp_min', type=float)
        data.weather = request.form.get('weather')
        data.wind_dir = request.form.get('wind_dir')
        data.year = data.date.year
        data.month = data.date.month

        db.session.commit()
        flash('天气数据更新成功', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'天气数据更新失败: {str(e)}', 'danger')

    return redirect(url_for('admin.admin_weather_data'))


@admin_bp.route('/admin/delete-weather-data/<int:id>')
@admin_required
def admin_delete_weather_data(id):
    try:
        data = CleanedHistoricalWeather.query.get_or_404(id)
        db.session.delete(data)
        db.session.commit()
        flash('天气数据删除成功', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'天气数据删除失败: {str(e)}', 'danger')

    return redirect(url_for('admin.admin_weather_data'))


@admin_bp.route('/admin/batch_delete_weather_data')
def admin_batch_delete_weather_data():
    ids = request.args.get('ids')
    if ids:
        ids_list = ids.split(',')
        try:
            ids_to_delete = [int(id) for id in ids_list]
            CleanedHistoricalWeather.query.filter(CleanedHistoricalWeather.id.in_(ids_to_delete)).delete(
                synchronize_session=False)
            db.session.commit()
            return jsonify({'success': True, 'message': '批量删除成功'})
        except Exception:
            db.session.rollback()
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'message': '批量删除失败'})
        finally:
            db.session.close()
    else:
        return jsonify({'success': False, 'message': '未选择任何数据'})


@admin_bp.route('/admin/prediction-models')
@admin_required
def admin_prediction_models():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    sort_order = request.args.get('sort_order', 'desc')
    search = request.args.get('search', '').strip()
    model_path = predictor.model_path

    existing_models = []
    if os.path.exists(model_path):
        existing_models = [f for f in os.listdir(model_path) if f.endswith('.joblib')]

    city_query = db.session.query(
        CleanedHistoricalWeather.city_name.distinct().label('city_name')
    )
    if search:
        city_query = city_query.filter(
            CleanedHistoricalWeather.city_name.ilike(f'%{search}%')
        )

    all_cities = [row.city_name for row in city_query.order_by(CleanedHistoricalWeather.city_name.asc()).all()]

    model_timestamps = {}
    for city in all_cities:
        model_file = f"{city}_weather_model.joblib"
        if model_file in existing_models:
            file_path = os.path.join(model_path, model_file)
            try:
                mtime = os.path.getmtime(file_path)
                model_timestamps[city] = datetime.fromtimestamp(mtime)
            except OSError:
                model_timestamps[city] = None
        else:
            model_timestamps[city] = None

    cities_with_trained = [{
        'city_name': city,
        'last_trained': model_timestamps.get(city)
    } for city in all_cities]

    reverse = (sort_order == 'desc')
    cities_with_trained.sort(
        key=lambda x: (
            not (x['last_trained'] is None) if reverse else (x['last_trained'] is None),
            x['last_trained']
        ),
        reverse=reverse
    )

    total = len(cities_with_trained)
    total_pages = math.ceil(total / per_page) if per_page else 1
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    end = start + per_page
    paginated_cities = cities_with_trained[start:end]
    cities = [city['city_name'] for city in paginated_cities]

    model_timestamps_display = {}
    for city in cities:
        timestamp = model_timestamps.get(city)
        model_timestamps_display[city] = timestamp.strftime('%Y-%m-%d %H:%M:%S') if timestamp else '未知'

    return render_template('admin/prediction_models.html',
                           cities=cities,
                           existing_models=existing_models,
                           model_timestamps=model_timestamps_display,
                           page=page,
                           total_pages=total_pages,
                           sort_order=sort_order,
                           search=search)


def clear_city_data_cache():
    """清除城市数据缓存"""
    extensions.city_data_cache = {}
    extensions.city_cache_time = 0


def get_city_data(search_term=''):
    cache_key = f"cities_{search_term}"
    current_time = time.time()
    if cache_key in extensions.city_data_cache and current_time - extensions.city_cache_time < CACHE_TIMEOUT:
        return extensions.city_data_cache[cache_key]

    query = db.session.query(
        CleanedHistoricalWeather.city_name,
        db.func.count(CleanedHistoricalWeather.id).label('record_count'),
        db.func.max(CleanedHistoricalWeather.date).label('latest_date')
    )
    if search_term:
        query = query.filter(CleanedHistoricalWeather.city_name.ilike(f'%{search_term}%'))
    cities = query.group_by(CleanedHistoricalWeather.city_name).order_by(db.desc('latest_date')).all()

    city_date_ranges = {}
    for city, _, latest in cities:
        earliest = db.session.query(db.func.min(CleanedHistoricalWeather.date)) \
            .filter(CleanedHistoricalWeather.city_name == city).scalar()
        city_date_ranges[city] = {
            'earliest': earliest.strftime('%Y-%m-%d') if earliest else '-',
            'latest': latest.strftime('%Y-%m-%d') if latest else '-'
        }

    extensions.city_data_cache[cache_key] = {
        'cities': [(city, count) for city, count, _ in cities],
        'city_date_ranges': city_date_ranges
    }
    extensions.city_cache_time = current_time
    return extensions.city_data_cache[cache_key]


@admin_bp.route('/admin/api/cities')
@admin_required
def admin_cities_api():
    try:
        search = request.args.get('search', '')
        page = request.args.get('page', 1, type=int)
        per_page = 20

        data = get_city_data(search)
        cities = data['cities']
        city_date_ranges = data['city_date_ranges']

        total_items = len(cities)
        total_pages = (total_items + per_page - 1) // per_page
        start_idx = (page - 1) * per_page
        end_idx = min(start_idx + per_page, total_items)
        current_page_cities = cities[start_idx:end_idx]

        city_list = [{
            'name': city,
            'record_count': record_count,
            'earliest_date': city_date_ranges.get(city, {}).get('earliest', '-'),
            'latest_date': city_date_ranges.get(city, {}).get('latest', '-')
        } for city, record_count in current_page_cities]

        return jsonify({
            'cities': city_list,
            'total_pages': total_pages,
            'current_page': page
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@admin_bp.route('/admin/cities')
@admin_required
def admin_cities():
    search = request.args.get('search', '')
    return render_template('admin/cities.html', search=search)


@admin_bp.route('/admin/add-city', methods=['POST'])
@admin_required
def admin_add_city():
    try:
        city_name = request.form.get('city_name')
        city_code = request.form.get('city_code', '')

        existing_city = CleanedHistoricalWeather.query.filter_by(city_name=city_name).first()
        if existing_city:
            flash(f'城市 {city_name} 已存在', 'warning')
            return redirect(url_for('admin.admin_cities'))

        today = datetime.now().date()
        new_city_record = CleanedHistoricalWeather(
            city_name=city_name,
            city_code=city_code if city_code else None,
            date=today,
            temp_max=25.0,
            temp_min=15.0,
            weather='晴',
            wind_dir='来财风',
            year=today.year,
            month=today.month
        )
        db.session.add(new_city_record)
        db.session.commit()

        clear_city_data_cache()
        flash(f'城市 {city_name} 添加成功', 'success')

    except Exception as e:
        db.session.rollback()
        flash(f'添加城市失败: {str(e)}', 'danger')

    return redirect(url_for('admin.admin_cities'))


@admin_bp.route('/admin/users')
@admin_required
def admin_users():
    current_app.logger.info("管理员访问用户列表")
    users = User.query.all()
    return render_template('admin/users.html', users=users)


@admin_bp.route('/admin/users/edit/<int:user_id>', methods=['GET', 'POST'])
@admin_required
def admin_edit_user(user_id):
    user = User.query.get_or_404(user_id)
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        phone = request.form.get('phone')
        bio = request.form.get('bio')
        location = request.form.get('location')
        occupation = request.form.get('occupation')
        if not username or not email:
            flash('用户名和邮箱不能为空。', 'danger')
            return render_template('admin/edit_user.html', user=user)
        existing_user = User.query.filter(User.username == username, User.id != user_id).first()
        if existing_user:
            flash('用户名已存在，请选择其他用户名。', 'danger')
            return render_template('admin/edit_user.html', user=user)
        existing_email = User.query.filter(User.email == email, User.id != user_id).first()
        if existing_email:
            flash('邮箱已存在，请选择其他邮箱。', 'danger')
            return render_template('admin/edit_user.html', user=user)

        try:
            user.username = username
            user.email = email
            user.phone = phone
            user.bio = bio
            user.location = location
            user.occupation = occupation
            if 'avatar_file' in request.files:
                avatar_file = request.files['avatar_file']
                if avatar_file.filename != '':
                    filename = secure_filename(avatar_file.filename)
                    upload_folder = os.path.join(current_app.static_folder, 'images', 'avatars')
                    os.makedirs(upload_folder, exist_ok=True)
                    avatar_file.save(os.path.join(upload_folder, filename))
                    user.avatar_file = filename
            db.session.commit()
            current_app.logger.info(f"管理员编辑了用户 (用户名: {username})")
            flash('用户信息已更新。', 'success')
            return redirect(url_for('admin.admin_users'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"更新用户 (ID: {user_id}) 信息时出错: {e}")
            flash('更新用户信息时发生错误。', 'danger')
    return render_template('admin/edit_user.html', user=user)


@admin_bp.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def admin_delete_user(user_id):
    user = User.query.get_or_404(user_id)
    try:
        db.session.delete(user)
        db.session.commit()
        current_app.logger.info(f"管理员删除了用户 (ID: {user_id})")
        flash('用户已删除。', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"删除用户 (ID: {user_id}) 时出错: {e}")
        flash('删除用户时发生错误。', 'danger')

    return redirect(url_for('admin.admin_users'))


@admin_bp.route('/admin/users/create', methods=['GET', 'POST'])
@admin_required
def admin_create_user():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        phone = request.form.get('phone')
        bio = request.form.get('bio')
        location = request.form.get('location')
        occupation = request.form.get('occupation')

        if not username:
            flash('用户名不能为空', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)
        if not email:
            flash('邮箱不能为空', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)
        if not password:
            flash('密码不能为空', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)

        if User.query.filter_by(username=username).first():
            flash('用户名已存在，请选择其他用户名', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)
        if User.query.filter_by(email=email).first():
            flash('邮箱已存在', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)

        try:
            new_user = User(username=username, email=email)
            new_user.set_password(password)
            new_user.phone = phone
            new_user.bio = bio
            new_user.location = location
            new_user.occupation = occupation
            if 'avatar_file' in request.files:
                avatar_file = request.files['avatar_file']
                if avatar_file and avatar_file.filename:
                    filename = secure_filename(f"avatar_{username}_{int(time.time())}.jpg")
                    upload_folder = current_app.config['UPLOAD_FOLDER']
                    os.makedirs(upload_folder, exist_ok=True)
                    avatar_file.save(os.path.join(upload_folder, filename))
                    new_user.avatar_file = filename
            db.session.add(new_user)
            db.session.commit()
            current_app.logger.info(f"管理员创建了新用户 (用户名: {username})")
            flash('新用户创建成功。', 'success')
            return redirect(url_for('admin.admin_users'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"创建新用户时出错: {e}")
            flash('创建新用户时发生错误。', 'danger')
            return render_template("admin/create_user.html", username=username, email=email, phone=phone, bio=bio,
                                   location=location, occupation=occupation)
    return render_template("admin/create_user.html")


@admin_bp.route('/admin/feedback', methods=['GET'])
@admin_required
def admin_feedback():
    """显示所有用户反馈."""
    feedbacks = Feedback.query.order_by(Feedback.timestamp.desc()).all()
    user_dict = {}
    for feedback in feedbacks:
        if feedback.user_id:
            user_dict[feedback.id] = User.query.get(feedback.user_id)
        else:
            user_dict[feedback.id] = None

    return render_template('admin/feedback.html', feedbacks=feedbacks, user_dict=user_dict)


@admin_bp.route('/admin/feedback/delete/<int:feedback_id>', methods=['POST'])
@login_required
def delete_feedback(feedback_id):
    """删除指定ID的反馈."""
    feedback = Feedback.query.get_or_404(feedback_id)
    db.session.delete(feedback)
    db.session.commit()
    flash("反馈已成功删除。", 'success')
    return redirect(url_for('admin.admin_feedback'))
