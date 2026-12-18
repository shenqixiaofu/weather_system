# 天气数据可视化系统

## 项目介绍

这是一个基于Python Flask开发的天气数据可视化系统，集成了数据采集、机器学习预测、实时天气查询、历史数据分析等功能。系统支持多用户管理、收藏地点、搜索历史记录，并提供丰富的可视化图表和预测分析功能。

## 功能特性

### 🌤️ 天气功能
- **实时天气查询**：支持全国各城市实时天气数据获取
- **7天天气预报**：提供未来7天的详细天气预报
- **24小时逐小时预报**：精确到小时的天气变化预测
- **历史天气数据**：存储和查询历史天气数据
- **天气预警信息**：获取官方天气预警通知

### 📊 数据可视化
- **温度趋势图**：展示温度变化趋势
- **降水量分析**：降雨量数据可视化
- **空气质量指数**：AQI数据图表展示
- **多城市对比**：支持多个城市数据对比
- **地图热力图**：全国天气状况地图展示

### 🤖 机器学习预测
- **天气预测模型**：基于历史数据的机器学习预测
- **多城市支持**：为多个主要城市训练专属预测模型
- **预测准确率评估**：模型性能实时监控
- **特征工程**：自动特征提取和选择

### 👥 用户管理
- **用户注册/登录**：完整的用户认证系统
- **个人资料管理**：用户信息和头像管理
- **收藏地点**：收藏常用城市快速查询
- **搜索历史**：记录用户搜索历史
- **管理员功能**：后台数据管理和系统设置

### 🔧 系统功能
- **定时数据更新**：自动爬取最新天气数据
- **数据备份**：数据库自动备份功能
- **系统监控**：运行状态和性能监控
- **日志记录**：完整的操作日志和错误日志

## 技术架构

### 后端技术栈
- **Flask**：轻量级Python Web框架
- **SQLAlchemy**：ORM框架，支持MySQL数据库
- **APScheduler**：定时任务调度
- **Scikit-learn**：机器学习库
- **Pandas/NumPy**：数据处理和分析

### 前端技术栈
- **Bootstrap 5**：响应式UI框架
- **ECharts**：数据可视化图表库
- **jQuery**：JavaScript库
- **FontAwesome**：图标库

### 数据存储
- **MySQL**：主数据库
- **Redis**：缓存和会话存储（可选）（当前系统暂无）
- **文件系统**：模型文件和静态资源存储

## 安装教程

### 环境要求
- Python 3.8+
- MySQL 5.7+
- Node.js 14+（前端构建，可选）

### 1. 克隆项目
```bash
git clone https://gitee.com/shenqixiaofu/weather_system.git
cd weather_system
```

### 2. 创建虚拟环境
```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux/Mac
python3 -m venv venv
source venv/bin/activate
```

### 3. 安装依赖
```bash
pip install -r requirements.txt
```

### 4. 配置数据库连接

1. 创建 MySQL 数据库：

```sql
CREATE DATABASE weather_system_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

2. 设置环境变量（`config.py` 不再写死密码，全部从环境变量读取）：

```bash
export DB_USER=root
export DB_PASSWORD=你的mysql密码
export DB_NAME=weather_system_db
```

也可以跳过上面三项，直接给整串连接地址：

```bash
export DATABASE_URL='mysql+pymysql://root:你的密码@localhost/weather_system_db'
```

> 要用管理后台的备份/恢复功能，`DB_PASSWORD` 必须设置——它内部走 `mysqldump` 命令行，需要单独传密码。
> 完整的变量清单见 `.env.example`。

### 5. 初始化数据库

两种方式任选：

```bash
# 方式一：导入仓库内已有的备份数据（backups/ 下任选一个，含完整历史天气）
mysql -u root -p weather_system_db < backups/backup_weather_system_db_20250516_172536_987.sql

# 方式二：按模型建空表，数据靠爬虫重新抓
python -c "from app import app, db; app.app_context().push(); db.create_all()"
```

> ⚠️ 不要用 `flask db upgrade`。`migrations/` 里只有一条迁移且 `down_revision = None`，在已有表的库上执行会失败，建表请走上面两种方式。

### 6. 配置 API 密钥

1. 注册和风天气账号：https://console.qweather.com
2. 拿到密钥后设成环境变量：

```bash
export HEFENG_API_KEY=你的密钥
export SECRET_KEY=随便一串随机字符
```

### 7. 启动应用
```bash
# 开发模式
python app.py

# 或者使用Flask命令
flask run --host=0.0.0.0 --port=5000
```

访问 http://localhost:5000 查看应用

## 使用说明

### 首次使用
1. 注册管理员账号：首次注册的用户自动成为管理员
2. 配置系统设置：登录后访问管理面板进行系统配置
3. 添加城市数据：运行数据爬取脚本初始化城市天气数据

### 基本功能
- **天气查询**：首页搜索框输入城市名查询天气
- **查看预报**：点击城市卡片查看详细预报
- **收藏城市**：点击星标图标收藏常用城市
- **历史数据**：访问历史数据页面查看过往记录

### 管理员功能
- **数据管理**：后台管理界面可以管理所有数据
- **用户管理**：查看和管理注册用户
- **系统设置**：配置网站标题、API密钥等
- **备份恢复**：手动或自动备份数据库

### 数据更新
系统支持自动和手动数据更新：
- **自动更新**：配置定时任务，每30分钟自动更新
- **手动更新**：管理员可手动触发数据更新
- **批量更新**：支持批量城市数据更新

## 项目结构
```
├── app.py                 # 应用工厂与入口（create_app）
├── extensions.py          # 共享扩展、全局状态与鉴权/日志装饰器
├── config.py              # 环境变量配置读取
├── requirements.txt       # Python依赖
├── routes/                # Flask Blueprint 路由模块
│   ├── auth.py            # 登录、注册、登出、登录态检查
│   ├── weather.py         # 首页、实时/预报/雷达/地图天气与反馈
│   ├── analysis.py        # 历史数据查询、预测视图、词云与趋势分析
│   ├── profile.py         # 个人主页、收藏、活动记录与账号设置
│   ├── admin.py           # 后台管理（数据/城市/用户/反馈/模型）
│   └── admin_ops.py       # 后台运维（爬虫触发、系统设置、备份恢复、报告）
├── models/                # 数据模型
│   ├── user_models.py     # 用户模型
│   ├── weather_models.py  # 天气模型
│   └── ...
├── spider/                # 数据爬虫与清洗
│   ├── weather_spider.py  # 历史天气分段爬虫
│   ├── fetch_reverse_crawling.js # 后半月接口 crypte 参数加密脚本
│   └── data_cleaner.py    # 数据清洗与去重入库
├── static/                # 静态资源
│   ├── css/               # 样式文件
│   ├── js/                # JavaScript
│   └── images/            # 图片资源
├── templates/             # HTML模板
├── migrations/            # 数据库迁移
├── logs/                  # 日志文件
└── backups/               # 数据库备份
```

## 历史天气爬虫与反爬逆向说明

`spider/weather_spider.py` 用于抓取 `lishi.tianqi.com` 自 2025 年 1 月 1 日起至当天的历史每日天气（最高温、最低温、天气状况、风向），整体分为**每个月前 10 天**与**当月剩余天数（约后 20 天）**两部分抓取后再合并入库：

1. **每月前 10 天（`fetch_month_data_first`，无需逆向）**
   - 直接请求静态页面 `GET https://lishi.tianqi.com/{city_pinyin}/{YYYYMM}.html`；
   - 页面首屏 HTML 的 `<ul class="thrui">` 中直接渲染了该月前 10 天的每日数据，使用 `BeautifulSoup(..., 'lxml')` 解析 `<li>` 下的 `<div>` 列即可提取，不需要额外加密签名。

2. **当月剩余天数（`fetch_month_data_remaining`，需要逆向反爬）**
   - 目标站点不会在首屏 HTML 吐出 10 号之后的数据，前端点击展开其余日期时改为异步请求：`POST https://lishi.tianqi.com/monthdata/{city_pinyin}/{YYYYMM}.html`（带 `X-Requested-With: XMLHttpRequest` 请求头）；
   - 该接口强制校验表单参数 **`crypte`**，同时配合动态 Cookie（`cityPy`、`cityPy_expire`、`Hm_lvt_*`）、随机请求头及代理池重试（响应中出现 `error.png` 视为触发反爬）。

3. **加密参数逆向实现（`spider/fetch_reverse_crawling.js`）**
   - 通过抓包与前端 JS 调试还原出签名函数 `encrypt(month, city)`：
     1. 取当前时间戳格式化为 `YYYYMMDDHHmmss`；
     2. 拼接明文字符串：`{city_pinyin}_{YYYYMMDDHHmmss}`；
     3. 使用 `crypto-js` 进行 **AES-CBC + Pkcs7** 填充加密（密钥 `key = "5ha5Z7cZ3WNbD3rA"`，偏移量 `iv = "AYk98XaiBwCi0Dst"`），输出的 Base64 密文即为表单字段 `crypte`。
   - Python 侧通过 `PyExecJS`（`execjs.compile(js_code).call('encrypt', date, city_pinyin)`）实时生成 `crypte` 发起 POST 请求；若返回的 JSON 被 `<p>...</p>` 包裹则截出其中 JSON 内容解析。
   - **运行依赖提醒**：`fetch_reverse_crawling.js` 依赖 `crypto-js`，手动跑爬虫前需安装 Node.js 并在项目根目录执行 `npm install`（读取 `package.json`）。

4. **合并与清洗入库**
   - `save_history_data` 将前后两部分数据合并按日期排序写入 `historical_weather_v1` 表；
   - `batch_crawl` 随后自动调用 `spider/data_cleaner.py` 的 `DataCleaner.execute_clean()`（日期规整、`-50℃~50℃` 温度区间校验、天气描述映射、按 `(city_code, date)` 去重），在事务内写入 `cleaned_weather` 表供分析与预测使用。


## 开发说明

### 添加新城市
1. 在 `spider/province_data.py` 中添加城市信息
2. 运行数据爬取脚本更新数据
3. 训练新的预测模型

### 自定义图表
1. 修改对应的HTML模板文件
2. 在 `static/js/` 中添加新的图表配置
3. 更新后端API接口

### 扩展功能
- 添加新的天气指标
- 集成新的天气API
- 开发移动端适配

## 贡献指南

我们欢迎社区贡献！请按以下步骤进行：

1. Fork 本仓库
2. 创建功能分支：`git checkout -b feature/AmazingFeature`
3. 提交更改：`git commit -m 'Add some AmazingFeature'`
4. 推送到分支：`git push origin feature/AmazingFeature`
5. 创建 Pull Request

### 开发规范
- 遵循PEP 8 Python编码规范
- 添加适当的注释和文档
- 更新相关测试用例
- 确保通过所有测试

## 许可证

本项目采用 MIT 许可证 - 查看 [LICENSE](LICENSE) 文件了解详情

## 联系方式

- Gitee 仓库：https://gitee.com/shenqixiaofu/weather_system
- GitHub 仓库：https://github.com/shenqixiaofu/weather_system
- 问题反馈：https://github.com/shenqixiaofu/weather_system/issues

## 致谢

- 感谢和风天气提供天气数据API
- 感谢Bootstrap和ECharts提供的优秀前端框架
- 感谢所有贡献者的支持

---

**注意**：这是一个毕业设计项目，代码仅供参考学习。在生产环境中使用时，请进行适当的安全加固和性能优化。