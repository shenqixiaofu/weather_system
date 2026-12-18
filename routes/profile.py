import json
import os
import re
import time
from datetime import datetime

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from werkzeug.utils import secure_filename

from extensions import BASE_DIR, allowed_file, db, record_activity
from models.feedback_models import Feedback
from models.user_models import FavoriteLocation, SearchHistory, User, UserActivity

profile_bp = Blueprint('profile', __name__)


@profile_bp.route('/profile')
@login_required
def profile():
    page = request.args.get('page', 1, type=int)
    activity_type = request.args.get('activity_type', None)
    show_all = request.args.get('show_all_activities', False, type=bool)

    if current_user.register_date:
        days_since_joined = (datetime.now() - current_user.register_date).days
    else:
        current_user.register_date = datetime.now()
        db.session.commit()
        days_since_joined = 0

    user_stats = {
        'views_count': UserActivity.query.filter_by(user_id=current_user.id).count(),
        'favorites_count': FavoriteLocation.query.filter_by(user_id=current_user.id).count(),
        'searches_count': UserActivity.query.filter_by(user_id=current_user.id, activity_type='search').count(),
        'days_since_joined': days_since_joined
    }

    activities_query = UserActivity.query.filter_by(user_id=current_user.id)
    if activity_type:
        activities_query = activities_query.filter_by(activity_type=activity_type)

    activities_query = activities_query.order_by(UserActivity.timestamp.desc())
    per_page = 50 if show_all else 5
    activities_pagination = activities_query.paginate(page=page, per_page=per_page, error_out=False)
    activities = activities_pagination.items

    favorite_locations = FavoriteLocation.query.filter_by(user_id=current_user.id).all()

    return render_template(
        'profile.html',
        user_stats=user_stats,
        user_activities=activities,
        has_more_activities=activities_pagination.has_next,
        current_page=page,
        activity_type=activity_type,
        favorite_locations=favorite_locations,
        user_theme=current_user.theme
    )


@profile_bp.route('/profile/load_more_activities')
@login_required
def load_more_activities():
    page = request.args.get('page', 1, type=int)
    activity_type = request.args.get('activity_type', None)

    activities_query = UserActivity.query.filter_by(user_id=current_user.id)
    if activity_type:
        activities_query = activities_query.filter_by(activity_type=activity_type)

    activities_query = activities_query.order_by(UserActivity.timestamp.desc())
    per_page = 5
    activities_pagination = activities_query.paginate(page=page, per_page=per_page, error_out=False)
    user_activities = activities_pagination.items

    html = render_template(
        'partials/activity_list.html',
        user_activities=user_activities
    )

    return jsonify({
        'html': html,
        'has_more': activities_pagination.has_next,
        'next_page': page + 1 if activities_pagination.has_next else page
    })


@profile_bp.route('/activity/delete/<int:activity_id>', methods=['GET', 'POST'])
@login_required
def delete_activity(activity_id):
    activity = UserActivity.query.get_or_404(activity_id)

    if activity.user_id != current_user.id:
        flash('你没有权限删除这条活动记录', 'danger')
        return redirect(url_for('profile.profile'))

    db.session.delete(activity)
    db.session.commit()

    flash('活动记录已删除', 'success')
    return redirect(url_for('profile.profile'))


@profile_bp.route('/activity/clear', methods=['POST'])
@login_required
def clear_activities():
    activity_type = request.form.get('activity_type')

    if activity_type and activity_type != 'all':
        UserActivity.query.filter_by(user_id=current_user.id, activity_type=activity_type).delete()
    else:
        UserActivity.query.filter_by(user_id=current_user.id).delete()

    db.session.commit()
    flash('活动记录已清空', 'success')
    return redirect(url_for('profile.profile'))


@profile_bp.route('/favorite/add/<city_name>', methods=['POST'])
@login_required
def add_favorite(city_name):
    existing = FavoriteLocation.query.filter_by(
        user_id=current_user.id,
        name=city_name
    ).first()

    if not existing:
        favorite = FavoriteLocation(
            user_id=current_user.id,
            name=city_name
        )
        db.session.add(favorite)
        db.session.commit()

        record_activity(
            activity_type='favorite',
            description=f'收藏了城市 {city_name}',
            icon='fa-star',
            related_data=city_name
        )

        flash(f'已将 {city_name} 添加到收藏', 'success')
    else:
        flash(f'{city_name} 已在收藏列表中', 'info')

    return redirect(url_for('profile.profile'))


@profile_bp.route('/favorites/list', methods=['GET'])
@login_required
def list_favorites():
    try:
        favorites = FavoriteLocation.query.filter_by(user_id=current_user.id).all()
        favorites_list = [
            {
                'id': favorite.id,
                'name': favorite.name,
                'added_on': favorite.added_on.strftime('%Y-%m-%d %H:%M:%S')
            }
            for favorite in favorites
        ]
        return jsonify({
            'success': True,
            'favorites': favorites_list
        })
    except Exception:
        return jsonify({
            'success': False,
            'message': '获取收藏列表失败'
        }), 500


@profile_bp.route('/favorite/remove/<city_name>', methods=['POST'])
@login_required
def remove_favorite(city_name):
    FavoriteLocation.query.filter_by(
        user_id=current_user.id,
        name=city_name
    ).delete()

    record_activity(
        activity_type='unfavorite',
        description=f'取消收藏城市 {city_name}',
        icon='fa-star-half',
        related_data=city_name
    )

    db.session.commit()
    flash(f'已将 {city_name} 从收藏中移除', 'success')
    return redirect(url_for('profile.profile'))


@profile_bp.route('/api/cities')
def get_cities():
    with open(os.path.join(BASE_DIR, 'spider', 'old_province_city.json'), 'r', encoding='utf-8') as f:
        cities_data = json.load(f)
    return jsonify(cities_data)


@profile_bp.route('/profile/update_preference', methods=['POST'])
@login_required
def update_preference():
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': '无效的请求数据'}), 400

        preference = data.get('preference')
        value = data.get('value')

        if preference is None or value is None:
            return jsonify({'success': False, 'message': '缺少必要的参数'}), 400

        json_path = os.path.join(BASE_DIR, 'spider', 'old_province_city.json')
        resp = jsonify({'success': True, 'message': '偏好设置已更新'})

        if preference == 'theme':
            resp.set_cookie('user_theme', value, max_age=30 * 24 * 60 * 60)

        preference_mapping = {
            'theme': 'theme',
            'email_weather_alerts': 'email_weather_alerts',
            'temp_unit': 'temp_unit',
            'defaultCity': 'default_city',
            'tempUnit': 'temp_unit',
            'language': 'language'
        }

        if preference not in preference_mapping:
            return jsonify({'success': False, 'message': '未知的偏好设置类型'}), 400

        if preference == 'defaultCity':
            current_app.logger.info(f"正在验证城市: {value}")
            if not os.path.exists(json_path):
                current_app.logger.error(f"城市数据文件不存在: {json_path}")
                return jsonify({'success': False, 'message': '城市数据文件不存在'}), 500

            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    cities_data = json.load(f)
                all_cities = [city for province in cities_data.values() for city in province]
                current_app.logger.info(f"可用城市列表: {all_cities}")

                if value not in all_cities:
                    current_app.logger.warning(f"无效的城市: {value}")
                    return jsonify({'success': False, 'message': '无效的城市'}), 400

            except json.JSONDecodeError:
                current_app.logger.error("城市数据文件解析错误")
                return jsonify({'success': False, 'message': '城市数据文件解析错误'}), 500
            except Exception as e:
                current_app.logger.error(f"读取城市数据失败: {str(e)}")
                return jsonify({'success': False, 'message': f'读取城市数据失败: {str(e)}'}), 500

        db_field = preference_mapping[preference]
        setattr(current_user, db_field, value)
        current_user.profile_updated_at = datetime.now()
        db.session.commit()
        return resp

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新用户偏好设置失败: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': f'更新失败: {str(e)}'}), 500


def validate_phone(phone):
    """验证手机号格式"""
    if not phone:
        return True
    pattern = r'^1[3-9]\d{9}$'
    return bool(re.match(pattern, phone))


@profile_bp.route('/profile/settings', methods=['GET', 'POST'])
@login_required
def profile_settings():
    if request.method == 'POST':
        try:
            username = request.form.get('username', '').strip()
            email = request.form.get('email', '').strip()
            phone = request.form.get('phone', '').strip()
            bio = request.form.get('bio', '').strip()
            location = request.form.get('location', '').strip()
            occupation = request.form.get('occupation', '').strip()

            if phone and not validate_phone(phone):
                flash('请输入正确的手机号码格式', 'danger')
                return redirect(url_for('profile.profile_settings'))

            current_user.username = username
            current_user.email = email
            current_user.phone = phone
            current_user.bio = bio
            current_user.location = location
            current_user.occupation = occupation
            current_user.profile_updated_at = datetime.now()

            if 'avatar' in request.files:
                file = request.files['avatar']
                if file and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    ext = filename.rsplit('.', 1)[1].lower()
                    new_filename = f"{current_user.id}_{int(time.time())}.{ext}"
                    file.save(os.path.join(current_app.config['UPLOAD_FOLDER'], new_filename))
                    current_user.avatar_file = new_filename

            db.session.commit()
            flash('个人资料更新成功！', 'success')
            return redirect(url_for('profile.profile_settings'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"更新个人资料失败: {str(e)}")
            flash('更新失败，请稍后重试', 'danger')
            return redirect(url_for('profile.profile_settings'))

    return render_template('profile_settings.html')


@profile_bp.route('/profile/change_password', methods=['POST'])
@login_required
def change_password():
    current_password = request.form.get('currentPassword')
    new_password = request.form.get('newPassword')
    confirm_password = request.form.get('confirmPassword')

    if not current_user.check_password(current_password):
        return jsonify({'status': 'error', 'message': '当前密码不正确'}), 400

    if new_password != confirm_password:
        return jsonify({'status': 'error', 'message': '两次输入的新密码不一致'}), 400

    current_user.set_password(new_password)
    db.session.commit()
    flash('密码修改成功', 'success')
    return jsonify({'status': 'success', 'message': '密码修改成功'}), 200


@profile_bp.route('/profile/clear_search_history', methods=['POST'])
@login_required
def clear_search_history():
    try:
        SearchHistory.query.filter_by(user_id=current_user.id).delete()
        UserActivity.query.filter_by(user_id=current_user.id, activity_type='search').delete()
        db.session.commit()
        return jsonify({"success": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": str(e)}), 500


@profile_bp.route('/profile/clear_browsing_data', methods=['POST'])
@login_required
def clear_browsing_data():
    try:
        SearchHistory.query.filter_by(user_id=current_user.id).delete()
        UserActivity.query.filter_by(user_id=current_user.id).delete()
        db.session.commit()
        return jsonify({
            'success': True,
            'message': '浏览数据已成功清除'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'清除数据时发生错误: {str(e)}'
        }), 500


@profile_bp.route('/profile/update-two-factor', methods=['POST'])
@login_required
def update_two_factor():
    try:
        data = request.get_json()
        is_enabled = data.get('enabled', False)
        current_user.two_factor_enabled = is_enabled
        db.session.commit()

        status = "启用" if is_enabled else "禁用"
        return jsonify({
            'success': True,
            'message': f'双因素认证已{status}'
        })
    except Exception:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': '操作失败'
        }), 400


@profile_bp.route('/profile/update-notification', methods=['POST'])
@login_required
def update_notification():
    try:
        data = request.get_json()
        setting = data.get('setting')
        enabled = data.get('enabled', False)

        notification_mapping = {
            'emailWeatherAlerts': 'email_weather_alerts',
            'emailWeeklyReport': 'email_weekly_report',
            'emailSystemUpdates': 'email_system_updates',
            'appWeatherAlerts': 'app_weather_alerts',
            'appDataUpdates': 'app_data_updates'
        }

        if setting not in notification_mapping:
            return jsonify({
                'success': False,
                'message': '无效的通知设置'
            }), 400

        db_field = notification_mapping[setting]
        setattr(current_user, db_field, enabled)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': '通知设置已更新'
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"通知设置更新失败: {str(e)}")
        return jsonify({
            'success': False,
            'message': '设置保存失败，请稍后再试'
        }), 500


@profile_bp.route('/favorite/remove_setting/<city_name>', methods=['POST'])
@login_required
def remove_favorite_settings(city_name):
    try:
        favorite = FavoriteLocation.query.filter_by(
            user_id=current_user.id,
            name=city_name
        ).first()

        if favorite:
            db.session.delete(favorite)
            db.session.commit()

            record_activity(
                activity_type='unfavorite',
                description=f'取消收藏城市 {city_name}',
                icon='fa-star-half',
                related_data=city_name
            )

            return jsonify({
                'success': True,
                'message': f'已将 {city_name} 从收藏中移除'
            })
        else:
            return jsonify({
                'success': False,
                'message': f'未找到城市 {city_name} 的收藏记录'
            }), 404
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'移除收藏失败: {str(e)}'
        }), 500


@profile_bp.route('/profile/delete_account', methods=['POST'])
@login_required
def delete_account():
    try:
        data = request.get_json()
        password = data.get('password')
        if not password or not current_user.check_password(password):
            return jsonify({'success': False, 'message': '密码错误'}), 400
        user_id = current_user.id
        UserActivity.query.filter_by(user_id=user_id).delete()
        FavoriteLocation.query.filter_by(user_id=user_id).delete()
        SearchHistory.query.filter_by(user_id=user_id).delete()
        Feedback.query.filter_by(user_id=user_id).delete()

        user = User.query.get(user_id)
        if user:
            db.session.delete(user)
        db.session.commit()
        logout_user()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500
