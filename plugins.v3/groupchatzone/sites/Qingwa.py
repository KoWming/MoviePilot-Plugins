from typing import Dict, Optional, Tuple
from urllib.parse import urljoin

from lxml import etree
from requests import RequestException
from requests.adapters import HTTPAdapter

from app.sdk.logging import logger
from app.sdk.utilities import StringUtils
from app.db.oper.site import SiteOper
from . import ISiteHandler

class QingwaHandler(ISiteHandler):
    """
    青蛙站点处理类
    """

    _DAILY_BONUS = {
        "id": 28, "name": "每日福利：1000蝌蚪",
        "a_type": "bonus", "a_amount": 1, "b_type": "bonus", "b_amount": 1000,
        "limit_amount": 1, "limit_duration": 1,
    }

    def __init__(self, site_info: dict):
        super().__init__(site_info)
        # 基类允许重试 POST。只对兑换接口禁用重试，保留查询和喊话原有策略。
        self.exchange_url = urljoin(self.site_url, "/api/bonus-shop/exchange")
        self.session.mount(self.exchange_url, HTTPAdapter(max_retries=0))
        self.shoutbox_url = urljoin(self.site_url, "/shoutbox.php")
        
    def match(self) -> bool:
        """
        判断是否为青蛙站点
        """
        site_name = self.site_name.lower()
        return "青蛙" in site_name
        
    def send_messagebox(self, message: str = None, callback=None) -> Tuple[bool, str]:
        """
        发送群聊区消息
        :param message: 消息内容
        :param callback: 回调函数
        :return: 发送结果
        """
        try:
            if not message:
                return False, "消息内容不能为空"
            
            # 调用父类方法
            result = super().send_messagebox(message, 
                                           lambda response: " ".join(etree.HTML(response.text).xpath("//ul[1]/li/text()")))

            # 保存结果
            if result[0]:
                # 发送成功
                self._last_message_result = result[1]
                logger.info(f"青蛙站点消息发送成功: {result[1]}")
            else:
                # 发送失败
                self._last_message_result = None
                error_msg = result[1] if result[1] else "发送失败"
                logger.error(f"青蛙站点消息发送失败: {error_msg}")
            
            return result
            
        except Exception as e:
            error_msg = f"发送消息时发生异常: {str(e)}"
            logger.error(f"青蛙站点消息发送异常: {error_msg}")
            self._last_message_result = None
            return False, error_msg
            
    def get_feedback(self, message: str = None) -> Optional[Dict]:
        """
        获取消息反馈
        :param message: 消息内容
        :return: 反馈信息字典
        """
        # 如果有最后一次消息发送结果,使用它
        if self._last_message_result:
            # 判断消息是否为"发了！"
            feedback_text = self._last_message_result
            if feedback_text == "发了！":
                feedback_text = f"{feedback_text}一般为10G！"
                
            return {
                "site": self.site_name,
                "message": message,
                "rewards": [{
                    "type": "青蛙",
                    "description": feedback_text,
                    "amount": "",
                    "unit": "",
                    "is_negative": False
                }]
            }
            
        # 如果都没有,返回默认反馈
        return {
            "site": self.site_name,
            "message": message,
            "rewards": [{
                "type": "青蛙",
                "description": "消息已发送",
                "amount": "",
                "unit": "",
                "is_negative": False
            }]
        }
        
    def get_username(self) -> Optional[str]:
        """
        获取用户名
        :return: 用户名或None
        """
        site_name = self.site_name
        site_domain = StringUtils.get_url_domain(self.site_url)
        
        try:
            user_data_list = SiteOper().get_userdata_latest()
            for user_data in user_data_list:
                if user_data.domain == site_domain:
                    logger.info(f"站点: {user_data.name}, 用户名: {user_data.username}")
                    return user_data.username
            
            logger.warning(f"未找到站点 {site_name} 的用户信息")
            return None
        except Exception as e:
            logger.error(f"获取站点 {site_name} 的用户信息失败: {str(e)}")
            return None

    def _daily_bonus_remaining(self) -> int:
        """校验福利商品并读取本账号剩余次数。limit_amount 是规则，limit 是余量。"""
        response = self.session.get(
            urljoin(self.site_url, "/api/bonus-shop/getItems"),
            timeout=30, allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError("商城请求失败")
        items = response.json()
        if not isinstance(items, list):
            raise ValueError("商城数据异常")
        matches = [
            item for item in items
            if isinstance(item, dict) and item.get("id") == self._DAILY_BONUS["id"]
        ]
        if len(matches) != 1:
            raise ValueError("未找到唯一的每日福利商品")
        item = matches[0]
        if any(type(item.get(k)) is not type(v) or item[k] != v for k, v in self._DAILY_BONUS.items()):
            raise ValueError("商品或兑换规则已变更")
        remaining = item.get("limit")
        if type(remaining) is not int or remaining not in (0, 1):
            raise ValueError("剩余次数异常")
        if remaining and (type(item.get("stock")) is not int or item["stock"] <= 0):
            raise ValueError("库存不足或异常")
        return remaining

    def buy_daily_bonus(self) -> Tuple[bool, str]:
        """单次提交，遇到超时或响应异常只回查商城。"""
        try:
            remaining = self._daily_bonus_remaining()
        except (RequestException, ValueError) as exc:
            logger.warning(f"青蛙每日福利查询失败，跳过购买：{type(exc).__name__}")
            return False, "无法确认商品、库存或剩余次数，未提交购买"
        if not remaining:
            logger.info("青蛙每日福利今日已领取，跳过购买")
            return True, "今日已领取，未重复购买"

        accepted = False
        try:
            response = self.session.post(
                self.exchange_url, data={"id": self._DAILY_BONUS["id"], "amount": 1},
                timeout=30, allow_redirects=False,
            )
            if response.status_code == 200:
                result = response.json()
                accepted = isinstance(result, dict) and result.get("success") is True
        except (RequestException, ValueError) as exc:
            logger.warning(f"青蛙每日福利提交响应异常，仅回查剩余次数：{type(exc).__name__}")

        try:
            if self._daily_bonus_remaining() == 0:
                if accepted:
                    logger.info("青蛙每日福利购买成功")
                    return True, "购买成功，消耗1蝌蚪，获得1000蝌蚪"
                logger.warning("青蛙每日福利额度已用完，本次购买结果未确认")
                return False, "今日额度已用完，本次购买结果未确认，未重试"
        except (RequestException, ValueError) as exc:
            logger.warning(f"青蛙每日福利回查失败：{type(exc).__name__}")

        logger.warning("青蛙每日福利购买结果未确认，未重试")
        return False, "购买结果未确认，请核对商城，未重复提交"
