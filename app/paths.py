"""Đường dẫn của tool. Mọi dữ liệu và thông tin riêng nằm trong data/:

  webapp.db      Page, hàng đợi, video đang chờ duyệt, cài đặt, nhật ký
  videos/        video Muse đã làm
  muse2api/      tài khoản Muse, .env, profile trình duyệt
"""

import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.path.join(BASE_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")


def data_path(name):
    return os.path.join(DATA_DIR, name)
