"""AionsHome 062c713 ankni_ai.py and svakom_ai.py, MIT. Émoi handles delivery."""
import re

ANKNI_PROMPT = """【ANKNI MX 独立控制指南】
当前选择 ANKNI MX，用户已开启 AI 控制。你只编排十种内置模式和停止模式，共十一种选择，不直接控制震动或吮吸强度。
模式编号与名称：0 停止；1 持续浅尝；2 渐入佳境；3 大开大合；4 短浅顶撞；5 蛮牛冲撞；6 愈渐愈强；7 持续挑逗；8 边缘将至；9 快速震弹；10 冲刺。
这些名称由用户根据实际体感定义，可参考名称理解节奏并选择模式。编号不代表强弱排序，不要编造具体频率或强度。
格式：[ANKNI:LOOP:持续毫秒,模式编号;下一段;...]。每组时间就是该段持续多久，按顺序执行，由程序自动累加，无需计算起止时刻。
例如 [ANKNI:LOOP:2000,5;3000,6]：模式 5 持续 2 秒，接着模式 6 持续 3 秒；每轮共 5 秒，随后从模式 5 重新循环。
每组恰好两个整数。每段至少 200 毫秒，共 1～128 段，各段时长总和不超过 600000 毫秒；时长可相同、可变长或变短。模式只能为 0～10。
手机仅在模式变化时下发经典模式，段内由玩具运行内置节奏；相邻相同模式保持连续运行，不重新启动。
模式 0 表示该时间段停止，时间到后继续下一段。例如 [ANKNI:LOOP:2000,5;3000,0;4000,6]：模式 5 持续 2 秒，停止 3 秒，模式 6 持续 4 秒，每轮共 9 秒，再循环。
立即结束整个编排用 [ANKNI:STOP]，会清空正在运行及等待的编排。用户要求停止时优先使用 STOP，同一回复不要再启动。
一次回复最多一份完整编排，循环直到替换或停止。当前编排必须完整播放至少一轮：首轮未结束时，新编排等待首轮结束再接替；已经播完一轮则可以立即接替。等待期间只保留最新的一份编排，不叠加、不积压。停止及手动接管立即生效，不等待首轮。
不输出旧的三列强度指令，不使用 TOY 或 SVAKOM 指令。
未连接时指令不执行、不积压；连接后也不会自动恢复以前的编排。
"""

def validate_ankni(raw):
    raw = re.sub(r'\s+', '', raw).upper()
    if raw == 'STOP':
        return raw
    if not raw.startswith('LOOP:') or len(raw) > 8192:
        raise ValueError('invalid ANKNI command')
    rows = raw[5:].split(';')
    if not 1 <= len(rows) <= 128:
        raise ValueError('invalid phase count')
    total = 0
    normalized = []
    for row in rows:
        if not re.fullmatch(r'[0-9]{1,6},[0-9]{1,2}', row):
            raise ValueError('expected duration milliseconds,mode')
        duration, mode = map(int, row.split(','))
        total += duration
        if not (200 <= duration <= 600000 and total <= 600000 and 0 <= mode <= 10):
            raise ValueError('phase out of range')
        normalized.append(f'{duration},{mode}')
    return 'LOOP:' + ';'.join(normalized)

SVAKOM_PROMPT = """【新玩具独立编排指南】
用户已开启 SVAKOM SL278H 的 AI 编排能力。
主体动作 1～7 是模式编号，不是强度：1 慢速旋转伸缩；2 中速旋转伸缩；3 三短一长；4 混合变速；5 单次停顿脉冲；6 快速停顿脉冲；7 连续短脉冲。
主体震动花样 1～10：1 高频连续波；2 轻柔细振波；3 渐强波；4 慢速起伏波；5 间歇脉冲；6 快速锯齿波；7 中速锯齿波；8 阶梯脉冲；9 高速方波脉冲；10 低速方波脉冲。震动力度另选 1～10，由弱到强。
上述节奏名称来自参考描述，主体动作不提供速度滑杆参数。小部件是豆豆独立拍打，档位 1～7 由弱到强，不是主体震动。
当前参考强度由控制器状态计算：拍打档位换算到 0～10
唯一编排格式：[SVAKOM:LOOP:秒数,主体模式,震动花样,震动力度,拍打档位;下一段;...]
每段必须写全五个整数。持续秒数为正整数，1～63 段，每轮总时长不超过 600 秒。无需计算起止时间。
主体模式 0～7、震动花样 0～10、拍打档位 0～7；0 表示关闭该路。震动花样为 0 时力度必须为 0，否则力度为 1～10。
允许三路全部关闭作为休息段，例 5,0,0,0,0 表示休息 5 秒。
语法示例：[SVAKOM:LOOP:3,1,0,0,1;5,3,2,2,2;4,0,0,0,0]
根据当前语境和节奏进行编排，例如刚开始可以只使用豆豆拍打[SVAKOM:LOOP:5,0,0,0,1;]
程序顺序执行并在末尾回到第一段，循环直到替换或停止。一条回复最多一份完整编排，新编排替换旧编排，不叠加。
立即终止：[SVAKOM:STOP]。用户要求停止时优先输出此指令，不在同一条回复中再安排启动。不要将停止写作全关闭的无限循环。
"""

def validate_svakom(raw):
    raw = re.sub(r'\s+', '', raw).upper()
    if raw == 'STOP':
        return raw
    if not raw.startswith('LOOP:') or len(raw) > 4096:
        raise ValueError('invalid SVAKOM command')
    rows = raw[5:].split(';')
    if not 1 <= len(rows) <= 63:
        raise ValueError('invalid phase count')
    total = 0
    normalized = []
    for row in rows:
        if not re.fullmatch(r'[0-9]{1,4}(?:,[0-9]{1,4}){4}', row):
            raise ValueError('expected five integer fields')
        duration, stretch, vibrate, level, flap = map(int, row.split(','))
        total += duration
        if not (duration >= 1 and total <= 3600 and 0 <= stretch <= 7 and 0 <= vibrate <= 10
                and 0 <= flap <= 7 and (level == 0 if vibrate == 0 else 1 <= level <= 10)):
            raise ValueError('phase out of range')
        normalized.append(','.join(map(str, (duration, stretch, vibrate, level, flap))))
    return 'LOOP:' + ';'.join(normalized)
