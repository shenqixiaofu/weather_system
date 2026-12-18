import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

from apscheduler.triggers.interval import IntervalTrigger
from flask import Flask, request
from flask_login import current_user

from config import Config
from extensions import BASE_DIR, babel, db, login_manager, migrate, scheduler
from models.systemsetting_models import SystemSetting
from models.user_models import User
from routes import register_blueprints
from routes.weather import update_provinces_temperature


def get_locale():
    if current_user.is_authenticated and getattr(current_user, 'language', None):
        return current_user.language
    return request.accept_languages.best_match(['zh_CN', 'en_US'])


def _configure_logging(app):
    log_folder = os.path.join(BASE_DIR, 'logs')
    os.makedirs(log_folder, exist_ok=True)
    log_file = os.path.join(log_folder, 'app.log')

    if not any(isinstance(h, RotatingFileHandler) for h in app.logger.handlers):
        handler = RotatingFileHandler(log_file, maxBytes=10240, backupCount=5, delay=True)
        handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        handler.setLevel(logging.INFO)
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
    app.logger.info('天气系统启动')


def _start_scheduler(app):
    if not scheduler.running:
        scheduler.add_job(
            func=lambda: update_provinces_temperature(app),
            trigger=IntervalTrigger(hours=12),
            id='update_provinces_job',
            replace_existing=True
        )
        scheduler.start()


def create_app():
    flask_app = Flask(__name__, static_folder='static')
    flask_app.config.from_object(Config)
    flask_app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'static/images/avatars')
    flask_app.config['BABEL_TRANSLATION_DIRECTORIES'] = 'translations'
    os.makedirs(flask_app.config['UPLOAD_FOLDER'], exist_ok=True)

    db.init_app(flask_app)
    migrate.init_app(flask_app, db)
    login_manager.init_app(flask_app)
    babel.init_app(flask_app, locale_selector=get_locale)

    _configure_logging(flask_app)
    register_blueprints(flask_app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    @flask_app.context_processor
    def inject_now():
        settings = SystemSetting.query.first()
        return {
            'now': datetime.now,
            'system_name': settings.system_name if settings and settings.system_name else '天气数据管理系统'
        }

    if not flask_app.debug or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        _start_scheduler(flask_app)

    return flask_app


app = create_app()


if __name__ == '__main__':
    app.run(debug=True)
