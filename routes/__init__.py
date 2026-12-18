from routes.auth import auth_bp
from routes.weather import weather_bp
from routes.analysis import analysis_bp
from routes.profile import profile_bp
from routes.admin import admin_bp
from routes.admin_ops import admin_ops_bp


def register_blueprints(app):
    app.register_blueprint(auth_bp)
    app.register_blueprint(weather_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(admin_ops_bp)
