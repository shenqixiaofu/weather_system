from datetime import datetime

from flask import Blueprint, current_app, flash, jsonify, make_response, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models.systemsetting_models import SystemSetting
from models.user_models import User

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = 'remember' in request.form

        if not username or not password:
            current_app.logger.warning('登录失败: 用户名或密码为空')
            flash('用户名和密码不能为空', 'error')
            return render_template('login.html')

        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user, remember=remember)
            current_app.logger.info(f'用户登录成功: {username}')
            next_page = request.args.get('next')
            flash('登录成功', 'success')
            return redirect(next_page or url_for('weather.index'))
        else:
            current_app.logger.warning(f'登录失败: 用户名或密码错误 - {username}')
            flash('用户名或密码错误', 'error')
            return render_template('login.html', username=username)

    return render_template('login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        if User.query.filter_by(username=username).first():
            current_app.logger.warning(f'注册失败: 用户名已存在 - {username}')
            flash(f'用户名 "{username}" 已被注册，请使用其他用户名', 'error')
            return redirect(url_for('auth.register'))
        if request.form['password'] != request.form['confirm_password']:
            current_app.logger.warning(f'注册失败: 密码不匹配 - {username}')
            flash('两次输入的密码不匹配')
            return redirect(url_for('auth.register'))

        try:
            new_user = User(
                username=username,
                register_date=datetime.now()
            )
            new_user.set_password(password)

            db.session.add(new_user)
            db.session.commit()
            current_app.logger.info(f'新用户注册成功: {username}')

            login_user(new_user)
            return redirect(url_for('weather.index'))
        except Exception as e:
            current_app.logger.error(f'注册失败: {str(e)}')
            db.session.rollback()
            flash('注册失败，请稍后重试')
            return redirect(url_for('auth.register'))
    return render_template('register.html')


@auth_bp.route('/logout')
@login_required
def logout():
    response = make_response(redirect(url_for('weather.index')))
    response.delete_cookie('lastSearchedCity')
    response.delete_cookie('locatedCity')
    response.delete_cookie('hasLocated')

    username = current_user.username
    logout_user()
    current_app.logger.info(f'用户退出登录: {username}')
    flash('您已成功退出登录', 'success')
    return response


@auth_bp.route('/favicon.ico')
def favicon():
    settings = SystemSetting.query.first()
    if settings and settings.system_logo:
        response = send_from_directory('static/images/logos', settings.system_logo)
    else:
        response = send_from_directory('static/images/favicons', 'favicon.ico')

    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@auth_bp.route('/check_login')
def check_login():
    """检查用户登录状态的 API"""
    return jsonify({'isLoggedIn': current_user.is_authenticated})
