import os
from datetime import datetime
from functools import wraps

from apscheduler.schedulers.background import BackgroundScheduler
from flask import current_app, flash, redirect, request, url_for
from flask_babel import Babel
from flask_login import LoginManager, current_user
from flask_migrate import Migrate

from models.user_models import SearchHistory, UserActivity
from models.weather_models import db
from utils.weather_predictor import WeatherPredictor

migrate = Migrate()
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
babel = Babel()
scheduler = BackgroundScheduler()
predictor = WeatherPredictor(days_to_predict=7)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKUP_FOLDER = os.path.join(BASE_DIR, 'backups')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# 存储爬取任务状态，供管理后台与 spider 共享
crawl_tasks = {}

# 城市列表缓存状态
city_data_cache = {}
city_cache_time = 0
CACHE_TIMEOUT = 60


def allowed_file(filename):
    """检查文件是否具有允许的扩展名"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def log_operation(operation_type):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            try:
                result = f(*args, **kwargs)
                current_app.logger.info(f'[{operation_type}] 操作成功: {f.__name__}')
                return result
            except Exception as e:
                current_app.logger.error(f'[{operation_type}] 操作失败: {f.__name__}, 错误: {str(e)}')
                raise
        return decorated_function
    return decorator


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('您需要以管理员身份登录才能访问此页面。', 'danger')
            return redirect(url_for('admin.admin_login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function


def record_search(query):
    if current_user.is_authenticated:
        search = SearchHistory(
            user_id=current_user.id,
            search_query=query
        )
        db.session.add(search)
        db.session.commit()


def record_activity(activity_type, description, icon, related_data=None):
    """
    记录用户活动并管理活动记录数量
    """
    if current_user.is_authenticated:
        try:
            activity = UserActivity(
                user_id=current_user.id,
                activity_type=activity_type,
                description=description,
                icon=icon,
                related_data=related_data,
                timestamp=datetime.now()
            )
            db.session.add(activity)

            activity_count = UserActivity.query.filter_by(user_id=current_user.id).count()
            max_activities = 1000
            if activity_count > max_activities:
                oldest_activities = UserActivity.query.filter_by(user_id=current_user.id) \
                    .order_by(UserActivity.timestamp) \
                    .limit(activity_count - max_activities).all()
                for old_activity in oldest_activities:
                    db.session.delete(old_activity)

            db.session.commit()
            return True
        except Exception as e:
            db.session.rollback()
            print(f"记录用户活动失败: {str(e)}")
            return False
    return False
