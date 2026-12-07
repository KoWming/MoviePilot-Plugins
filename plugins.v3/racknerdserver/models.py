from typing import Optional

from pydantic import BaseModel, Field


class UsageData(BaseModel):
    """服务器资源占用数据"""

    total: int = Field(default=0, description="总容量，单位字节")
    used: int = Field(default=0, description="已用容量，单位字节")
    free: int = Field(default=0, description="可用容量，单位字节")
    percent: float = Field(default=0.0, description="使用百分比")


class ServerStatusData(BaseModel):
    """RackNerd 服务器状态数据"""

    name: str = Field(default="", description="服务器展示名称")
    state: str = Field(default="unknown", description="运行状态：online/offline/disabled/unknown")
    hostname: Optional[str] = Field(default=None, description="服务器主机名")
    ip: Optional[str] = Field(default=None, description="服务器主 IP")
    os: Optional[str] = Field(default=None, description="操作系统")
    template: Optional[str] = Field(default=None, description="系统模板")
    checked_at: Optional[str] = Field(default=None, description="最近一次采集时间")
    error: Optional[str] = Field(default=None, description="最近一次采集错误")
    traffic: Optional[UsageData] = Field(default=None, description="流量占用")
    disk: Optional[UsageData] = Field(default=None, description="硬盘占用")
    memory: Optional[UsageData] = Field(default=None, description="内存占用")
