#!/bin/bash
# ============================================================================
# EHR21 Half ROS2 控制器启动脚本
#
# 适用于天行者半身机器人控制器
# 支持仿真和真机两种模式
# 自动后台运行，同时输出到终端和日志文件
# ============================================================================

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # 无颜色

# 定位工作空间根目录 (需含 install/setup.bash，支持通过符号链接从任意位置调用)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_ROOT="${SCRIPT_DIR}"
while [ ! -f "${WS_ROOT}/install/setup.bash" ] && [ "${WS_ROOT}" != "/" ]; do
  WS_ROOT="$(dirname "${WS_ROOT}")"
done
if [ ! -f "${WS_ROOT}/install/setup.bash" ]; then
  echo -e "${RED}❌ 错误: 找不到工作空间 (需含 install/setup.bash)，请先执行 build.sh 编译${NC}"
  exit 1
fi
cd "${WS_ROOT}" || exit 1
LOG_DIR="${EHR_LOG_DIR:-}"
PID_FILE="${WS_ROOT}/pid.txt"

# 真机通常以 root 启动，不能依赖登录用户的 ~/.bashrc 提供第三方库路径。
setup_third_party_environment() {
  local third_party="${EHR_THIRD_PARTY:-}"
  local bundled_third_party="${WS_ROOT}/third_party"
  local lib_dir
  local ethercat_root="${EHR_ETHERCAT_ROOT:-}"

  # A portable release must not accidentally use a developer's environment
  # override or another machine's /eir installation.
  if [ -d "${bundled_third_party}" ]; then
    third_party="${bundled_third_party}"
  elif [ -z "${third_party}" ]; then
    third_party="/eir/lib/ehr_third_party"
  fi

  local -a lib_dirs=(
    "${third_party}/eigenpy/install/lib"
    "${third_party}/eigenpy/build/lib"
    # Local development installations use the build tree; deployed systems may
    # provide the same library under an install tree.
    "${third_party}/coal/build/lib"
    "${third_party}/coal/install/lib"
    "${third_party}/openrobots/lib"
    "/opt/openrobots/lib"
    "${third_party}/mujoco337/lib"
    "${third_party}/pinocchio/install/lib"
    "${third_party}/build/eiquadprog"
    "${third_party}/build/libode"
    "${third_party}/build/qpOASES/libs"
    "${third_party}/build/lib"
    "${third_party}/build"
    "${third_party}/osqp/build/out"
    "${third_party}/libtorch/lib"
    "${third_party}/ehr_deps/lib"
    "${third_party}/etherlab/lib"
    "/opt/etherlab/lib"
    "${HOME}/etherlab/lib"
  )

  if [ -n "${ethercat_root}" ]; then
    lib_dirs+=("${ethercat_root}/lib")
  fi

  if [ -d "${third_party}" ]; then
    export EHR_THIRD_PARTY="${third_party}"
  fi
  for lib_dir in "${lib_dirs[@]}"; do
    [ -d "${lib_dir}" ] || continue
    case ":${LD_LIBRARY_PATH:-}:" in
      *":${lib_dir}:"*) ;;
      *) LD_LIBRARY_PATH="${lib_dir}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" ;;
    esac
  done
  export LD_LIBRARY_PATH
}

setup_third_party_environment

# 创建日志目录
if [ -z "${LOG_DIR}" ]; then
  if [ -d "/eir/log" ] && [ -w "/eir/log" ]; then
    LOG_DIR="/eir/log/ctrl_log"
  else
    LOG_DIR="${WS_ROOT}/log/ctrl_log"
  fi
fi
export EHR_LOG_DIR="${LOG_DIR}"
if ! mkdir -p "${LOG_DIR}"; then
  echo -e "${RED}无法创建日志目录: ${LOG_DIR}${NC}"
  exit 1
fi

# 生成日志文件名（精确到秒）
generate_log_filename() {
  local mode=$1
  local timestamp=$(date +"%Y%m%d_%H%M%S")
  echo "${LOG_DIR}/${mode}_${timestamp}.log"
}

# 带日志的启动函数（setsid后台运行，同时输出到终端和日志文件）
run_with_log() {
  local log_file=$1
  shift

  if ! : > "${log_file}"; then
    echo -e "${RED}无法创建终端日志 ${log_file}${NC}"
    return 1
  fi

  # Publish the new primary terminal log with an atomic symlink replacement.
  # The component flight recorders never update this shared link.
  local latest_tmp="${LOG_DIR}/.latest.log.$$"
  if ! ln -s "${log_file}" "${latest_tmp}" || ! mv -Tf "${latest_tmp}" "${LOG_DIR}/latest.log"; then
    rm -f "${latest_tmp}"
    echo -e "${RED}无法原子更新 ${LOG_DIR}/latest.log${NC}"
    return 1
  fi
  echo -e "${CYAN}📝 日志文件: ${log_file}${NC}"
  echo -e "${CYAN}📝 PID 文件: ${PID_FILE}${NC}"
  echo -e "${CYAN}   使用 'tail -f ${log_file}' 查看实时日志${NC}"
  echo -e "${CYAN}   使用 './run.sh --stop' 停止程序${NC}"
  echo -e "${CYAN}   按 Ctrl+C 可退出日志查看（程序继续后台运行）${NC}"
  echo ""

  # 使用 setsid 创建新会话，完全隔离信号
  # 这样 Ctrl+C 只会影响 tail，不会影响后台程序
  if command -v stdbuf &> /dev/null; then
    setsid stdbuf -oL -eL "$@" >> "${log_file}" 2>&1 &
  else
    setsid "$@" >> "${log_file}" 2>&1 &
  fi

  # 保存 PID 和 SID（session ID），用于后续清理整个会话
  local pid=$!
  local sid=$(ps -o sess= -p "$pid" 2>/dev/null | tr -d ' ')
  if [ -n "$sid" ]; then
    echo "${pid} ${sid}" > "${PID_FILE}"
    echo -e "${GREEN}✅ 程序已启动，PID: ${pid}, SID: ${sid}${NC}"
  else
    echo "$pid" > "${PID_FILE}"
    echo -e "${GREEN}✅ 程序已启动，PID: ${pid}${NC}"
  fi
  disown "$pid" 2>/dev/null  # 从当前 shell 的作业控制中移除
  echo ""

  # 等待进程启动并检查是否成功
  sleep 1
  if ! kill -0 "$pid" 2>/dev/null; then
    echo -e "${RED}❌ 程序启动失败，请检查日志${NC}"
    tail -20 "${log_file}"
    return 1
  fi

  # 捕获 SIGINT (Ctrl+C)，只退出 tail，不影响后台程序
  trap "echo -e '\n${GREEN}✅ 已退出日志查看，程序继续在后台运行 (PID: ${pid})${NC}'; exit 0" SIGINT SIGTERM

  # 从第一行显示已有启动日志，然后继续实时跟随。
  tail --pid="${pid}" -n +1 -f "${log_file}"
}

# 检查进程是否属于 root（非当前用户）且无法被 kill
# 返回 0 表示存在 root 进程无权限终止
check_root_process() {
  local pids="$*"
  for p in $pids; do
    local owner=$(ps -o user= -p "$p" 2>/dev/null | tr -d ' ')
    if [ "$owner" = "root" ] && [ "$(id -u)" != "0" ]; then
      return 0
    fi
  done
  return 1
}

# 获取 root 进程列表（用于报告）
get_root_pids() {
  local pids="$*"
  local result=""
  for p in $pids; do
    local owner=$(ps -o user= -p "$p" 2>/dev/null | tr -d ' ')
    if [ "$owner" = "root" ] && [ "$(id -u)" != "0" ]; then
      result="$result $p"
    fi
  done
  echo "$result" | tr ' ' '\n' | sed '/^$/d' | tr '\n' ' '
}

# 检查单个进程是否可被当前用户终止
can_kill() {
  local pid=$1
  # 进程不存在 → 无需 kill
  kill -0 "$pid" 2>/dev/null || return 0
  # 尝试发送信号 0（不实际发信号，只检查权限）
  kill -0 "$pid" 2>/dev/null && return 0
  return 1
}

# 通过 SID（session ID）杀掉整个会话的所有进程
# 比 kill 进程组更彻底：ros2 launch 子进程可能在不同进程组但同会话
kill_session() {
  local sid=$1
  local sig=${2:-INT}
  local mypid=$$
  local myppid=$PPID
  ps -s "$sid" -o pid= 2>/dev/null | while read p; do
    [ "$p" = "$mypid" ] && continue
    [ "$p" = "$myppid" ] && continue
    [ "$p" = "1" ] && continue
    kill -"$sig" "$p" 2>/dev/null
  done
}

# 严格匹配控制器进程（避免误匹配 build 输出、编辑器等）
find_controller_processes() {
  # 只匹配 ros2 launch 启动的 prime_collected2 控制器进程
  pgrep -f "^ros2 .*launch.*prime_collected2" 2>/dev/null || true
}

find_controller_nodes() {
  # 匹配 prime_collected2 可执行文件进程（非 ros2 launch 情况）
  pgrep -f "^${WS_ROOT}/install/prime_collected2/lib/prime_collected2/prime_collected2([[:space:]]|$)" 2>/dev/null || true
}

find_managed_rviz_processes() {
  # 仅清理本项目默认 namespace 下脱离 launch 会话的 RViz，兼容旧版名称。
  pgrep -f "^/opt/ros/.*/lib/rviz2/rviz2 .*__ns:=/(ehr21g_half_test|ehr_half(_pro)?_001|ehr02_half(_pro)?_001)([[:space:]]|$)" 2>/dev/null || true
}

# 停止运行的程序
stop_program() {
  local stopped_any=false

  if [ -f "${PID_FILE}" ]; then
    local pid_line=$(cat "${PID_FILE}")
    local pid=$(echo "$pid_line" | awk '{print $1}')
    local sid=$(echo "$pid_line" | awk '{print $2}')

    # 优先用 SID 清理整个会话
    if [ -n "$sid" ] && ps -s "$sid" -o pid= >/dev/null 2>&1; then
      echo -e "${YELLOW}正在停止会话 SID:${sid} 中的所有进程...${NC}"
      kill_session "$sid" "INT"
      local wait_count=0
      while ps -s "$sid" -o pid= >/dev/null 2>&1 && [ $wait_count -lt 10 ]; do
        sleep 0.5
        wait_count=$((wait_count + 1))
        echo -ne "\r${YELLOW}等待程序退出... ${wait_count}/10${NC}"
      done
      echo ""
      if ps -s "$sid" -o pid= >/dev/null 2>&1; then
        echo -e "${YELLOW}程序未响应，强制终止会话...${NC}"
        kill_session "$sid" "9"
        sleep 0.5
      fi
      stopped_any=true

    elif kill -0 "$pid" 2>/dev/null; then
      echo -e "${YELLOW}正在停止程序 (PID: ${pid})...${NC}"
      kill -INT -"$pid" 2>/dev/null || kill -INT "$pid" 2>/dev/null
      local wait_count=0
      while kill -0 "$pid" 2>/dev/null && [ $wait_count -lt 10 ]; do
        sleep 0.5
        wait_count=$((wait_count + 1))
        echo -ne "\r${YELLOW}等待程序退出... ${wait_count}/10${NC}"
      done
      echo ""
      if kill -0 "$pid" 2>/dev/null; then
        echo -e "${YELLOW}程序未响应，强制终止...${NC}"
        kill -9 -"$pid" 2>/dev/null || kill -9 "$pid" 2>/dev/null
        sleep 0.5
      fi
      stopped_any=true
    fi

    rm -f "${PID_FILE}"
  fi

  # 兜底：清理可能残留的控制器进程
  local ros2_pids=$(find_controller_processes)
  local ctrl_pids=$(find_controller_nodes)
  local rviz_pids=$(find_managed_rviz_processes)
  local all_pids="$ros2_pids $ctrl_pids $rviz_pids"

  # 检查 root 进程
  if check_root_process "$all_pids"; then
    local root_pids=$(get_root_pids "$all_pids")
    echo -e "${RED}❌ 以下进程由 root 启动，普通用户无法终止:${NC}"
    for p in $root_pids; do
      ps -p "$p" -o pid,user,cmd --no-headers 2>/dev/null | sed 's/^/    /'
    done
    echo -e "${YELLOW}请使用: ${CYAN}sudo ./run.sh --stop${NC}${YELLOW} 来清理${NC}"
    # root 进程不影响 PID 文件清理
    [ -n "$ros2_pids" ] || [ -n "$ctrl_pids" ] || [ -n "$rviz_pids" ] && stopped_any=true
  else
    for p in $ros2_pids $ctrl_pids $rviz_pids; do
      [ "$p" = "$$" ] && continue
      echo -e "${YELLOW}清理残留进程 PID:${p}...${NC}"
      kill -INT "$p" 2>/dev/null
    done
    sleep 1
    for p in $ros2_pids $ctrl_pids $rviz_pids; do
      [ "$p" = "$$" ] && continue
      kill -0 "$p" 2>/dev/null && kill -9 "$p" 2>/dev/null
    done
    stopped_any=true
  fi

  if [ "$stopped_any" = true ]; then
    sleep 0.3  # 等待端口等资源释放
    echo -e "${GREEN}✅ 程序已停止${NC}"
  else
    echo -e "${GREEN}   未发现运行中的控制程序${NC}"
  fi
}

# 启动前检查并停止已有程序（必须先结束旧进程再运行）
# 检测：1) PID/SID 文件中的进程  2) ros2 launch prime_collected2  3) prime_collected2 控制器进程
check_and_stop_existing() {
  echo -e "${CYAN}🔍 检测是否有控制程序正在运行...（若有则先结束再启动）${NC}"

  local found_running=false
  local pid=""
  local sid=""

  # 1. 检查 PID 文件
  if [ -f "${PID_FILE}" ]; then
    local pid_line=$(cat "${PID_FILE}")
    pid=$(echo "$pid_line" | awk '{print $1}')
    sid=$(echo "$pid_line" | awk '{print $2}')

    # 优先用 SID 检测
    if [ -n "$sid" ] && ps -s "$sid" -o pid= >/dev/null 2>&1; then
      found_running=true
    elif kill -0 "$pid" 2>/dev/null; then
      found_running=true
    else
      rm -f "${PID_FILE}"
    fi
  fi

  # 2. 精确检测 ros2 launch 控制器进程
  if [ "$found_running" = false ]; then
    local ros2_pids=$(find_controller_processes)
    if [ -n "$ros2_pids" ]; then
      found_running=true
      pid="$ros2_pids"
    fi
  fi

  # 3. 精确检测控制器可执行文件进程
  if [ "$found_running" = false ]; then
    local ctrl_pids=$(find_controller_nodes)
    if [ -n "$ctrl_pids" ]; then
      found_running=true
      pid="$ctrl_pids"
    fi
  fi

  # 发现运行中的程序，提示并停止
  if [ "$found_running" = true ]; then
    echo -e "${YELLOW}⚠️  检测到已有程序在运行${NC}"

    # 检查是否有 root 进程，如果有则提示用 sudo
    local all_found=$(find_controller_processes; find_controller_nodes)
    if check_root_process "$all_found"; then
      local root_pids=$(get_root_pids "$all_found")
      echo -e "${RED}   ❌ 以下进程由 root 启动，普通用户无法终止:${NC}"
      for p in $root_pids; do
        ps -p "$p" -o pid,user,cmd --no-headers 2>/dev/null | sed 's/^/       /'
      done
      echo -e "${YELLOW}   请使用: ${CYAN}sudo ./run.sh --stop${NC}${YELLOW} 来清理${NC}"
      echo -e "${RED}   ❌ 无法继续，请先手动停止旧程序${NC}"
      exit 1
    fi

    echo -e "${YELLOW}   正在自动停止...${NC}"
    echo ""

    # 有 SID 则用会话级清理
    if [ -n "$sid" ] && ps -s "$sid" -o pid= >/dev/null 2>&1; then
      kill_session "$sid" "INT"
    elif [ -f "${PID_FILE}" ]; then
      local file_pid=$(echo "$(cat "${PID_FILE}")" | awk '{print $1}')
      kill -INT -"$file_pid" 2>/dev/null || kill -INT "$file_pid" 2>/dev/null
    else
      for p in $pid; do
        kill -INT "$p" 2>/dev/null
      done
    fi

    # 等待退出
    local wait_count=0
    local still_running=true
    while [ $wait_count -lt 10 ]; do
      sleep 0.5
      wait_count=$((wait_count + 1))
      # 检查是否还在运行
      if [ -n "$sid" ] && [ -f "${PID_FILE}" ]; then
        ps -s "$sid" -o pid= >/dev/null 2>&1 || { still_running=false; break; }
      elif [ -f "${PID_FILE}" ]; then
        local file_pid=$(echo "$(cat "${PID_FILE}")" | awk '{print $1}')
        kill -0 "$file_pid" 2>/dev/null || { still_running=false; break; }
      else
        local ros2_chk=$(find_controller_processes)
        local ctrl_chk=$(find_controller_nodes)
        [ -z "$ros2_chk" ] && [ -z "$ctrl_chk" ] && { still_running=false; break; }
      fi
      echo -ne "\r${YELLOW}   等待程序退出... ${wait_count}/10${NC}"
    done
    echo ""

    # 强制终止
    if [ "$still_running" = true ]; then
      echo -e "${YELLOW}   程序未响应，强制终止...${NC}"
      if [ -n "$sid" ] && [ -f "${PID_FILE}" ]; then
        kill_session "$sid" "9"
      elif [ -f "${PID_FILE}" ]; then
        local file_pid=$(echo "$(cat "${PID_FILE}")" | awk '{print $1}')
        kill -9 -"$file_pid" 2>/dev/null || kill -9 "$file_pid" 2>/dev/null
      else
        local ros2_chk=$(find_controller_processes)
        local ctrl_chk=$(find_controller_nodes)
        for p in $ros2_chk $ctrl_chk; do
          [ "$p" = "$$" ] && continue
          kill -9 "$p" 2>/dev/null
        done
      fi
      sleep 0.5
    fi

    rm -f "${PID_FILE}"
    echo -e "${GREEN}✅ 已停止旧程序，准备启动新程序...${NC}"
    echo ""
    sleep 0.5
  else
    echo -e "${GREEN}   未发现运行中的控制程序，直接启动${NC}"
    echo ""
  fi
}

# 查看程序状态
check_status() {
  if [ -f "${PID_FILE}" ]; then
    local pid_line=$(cat "${PID_FILE}")
    local pid=$(echo "$pid_line" | awk '{print $1}')
    local sid=$(echo "$pid_line" | awk '{print $2}')
    if kill -0 "$pid" 2>/dev/null; then
      echo -e "${GREEN}✅ 程序正在后台运行${NC}"
      echo -e "${CYAN}   主进程 PID: ${pid}${NC}"
      [ -n "$sid" ] && echo -e "${CYAN}   会话 SID: ${sid}${NC}"
      echo -e "${CYAN}   使用 './run.sh --stop' 停止程序${NC}"
      echo -e "${CYAN}   使用 'tail -F ${LOG_DIR}/latest.log' 查看日志${NC}"
      echo ""
      echo -e "${CYAN}进程树:${NC}"
      pstree -p "$pid" 2>/dev/null || ps --forest -g "$pid" -o pid,ppid,cmd,etime 2>/dev/null || \
        ps -p "$pid" -o pid,ppid,cmd,etime --no-headers 2>/dev/null
      echo ""
      local latest_log=$(ls -1t "${LOG_DIR}"/*.log 2>/dev/null | head -1)
      if [ -n "$latest_log" ]; then
        echo -e "${CYAN}最近日志 (${latest_log}):${NC}"
        tail -5 "$latest_log"
      fi
    else
      echo -e "${YELLOW}程序 (PID: ${pid}) 已停止运行${NC}"
      rm -f "${PID_FILE}"
    fi
  else
    echo -e "${YELLOW}未找到 PID 文件，程序可能未在运行${NC}"
    # 精确检测残留进程
    local ros2_pids=$(find_controller_processes)
    local ctrl_pids=$(find_controller_nodes)
    if [ -n "$ros2_pids" ] || [ -n "$ctrl_pids" ]; then
      echo -e "${YELLOW}但发现可能相关的残留进程:${NC}"
      for p in $ros2_pids $ctrl_pids; do
        ps -p "$p" -o pid,cmd,etime --no-headers 2>/dev/null
      done
      echo -e "${YELLOW}运行 './run.sh --stop' 来清理${NC}"
    fi
  fi
}

# 启动函数
launch_sim() {
  clear
  # 启动前检查并停止已有程序
  check_and_stop_existing
  local log_file=$(generate_log_filename "${ROBOT_VARIANT}_sim")
  echo -e "${GREEN}🚀 启动 ${ROBOT_DISPLAY} 仿真... (RViz: ${YELLOW}${USE_RVIZ}${NC})${NC}"
  echo -e "${GREEN}   Robot Profile: ${ROBOT_VARIANT}${NC}"
  
  # 写入日志头
  {
    echo "========================================"
    echo "${ROBOT_DISPLAY} 仿真启动日志"
    echo "启动时间: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "Robot Profile: ${ROBOT_VARIANT}"
    echo "RViz: ${USE_RVIZ}"
    echo "========================================"
    echo ""
  } > "${log_file}"
  
  export PINO_ROOT="${EHR_THIRD_PARTY:-/eir/lib/ehr_third_party}/pinocchio/install"
  export CMAKE_PREFIX_PATH=$PINO_ROOT:$CMAKE_PREFIX_PATH
  # 自动加载工作区环境
  if [ -f install/setup.bash ]; then
    source install/setup.bash
  else
    echo -e "${RED}找不到 install/setup.bash，请先执行 build.sh${NC}"
    exit 1
  fi
  
  run_with_log "${log_file}" ros2 launch prime_collected2 prime_controller2_ehr_half.launch.py \
    hardware:=false robot_variant:=${ROBOT_VARIANT} use_rviz:=${USE_RVIZ}
}

launch_real() {
  clear
  # 启动前检查并停止已有程序
  check_and_stop_existing
  local log_file=$(generate_log_filename "${ROBOT_VARIANT}_real")
  echo -e "${GREEN}🤖 启动 ${ROBOT_DISPLAY} 真机... (RViz: ${YELLOW}${USE_RVIZ}${NC})${NC}"
  echo -e "${GREEN}   Robot Profile: ${ROBOT_VARIANT}${NC}"
  
  # 写入日志头
  {
    echo "========================================"
    echo "${ROBOT_DISPLAY} 真机启动日志"
    echo "启动时间: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "Robot Profile: ${ROBOT_VARIANT}"
    echo "RViz: ${USE_RVIZ}"
    echo "========================================"
    echo ""
  } > "${log_file}"
  
  export PINO_ROOT="${EHR_THIRD_PARTY:-/eir/lib/ehr_third_party}/pinocchio/install"
  export CMAKE_PREFIX_PATH=$PINO_ROOT:$CMAKE_PREFIX_PATH
  if [ -f install/setup.bash ]; then
    source install/setup.bash
  else
    echo -e "${RED}找不到 install/setup.bash，请先执行 build.sh${NC}"
    exit 1
  fi
  
  run_with_log "${log_file}" ros2 launch prime_collected2 prime_controller2_ehr_half.launch.py \
    hardware:=true robot_variant:=${ROBOT_VARIANT} use_rviz:=${USE_RVIZ}
}

# 调参工具启动函数
launch_param_adj() {
  local config_type=$1  # sim 或 real
  clear
  # 启动前检查并停止已有程序
  check_and_stop_existing
  local log_file=$(generate_log_filename "param_${config_type}")
  echo -e "${GREEN}🔧 启动调参工具 (${YELLOW}${config_type}${GREEN} 配置)${NC}"
  
  # 写入日志头
  {
    echo "========================================"
    echo "EHR21 Half 调参工具启动日志 (${config_type})"
    echo "启动时间: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "RViz: ${USE_RVIZ}"
    echo "========================================"
    echo ""
  } > "${log_file}"
  
  export PINO_ROOT="${EHR_THIRD_PARTY:-/eir/lib/ehr_third_party}/pinocchio/install"
  export CMAKE_PREFIX_PATH=$PINO_ROOT:$CMAKE_PREFIX_PATH
  if [ -f install/setup.bash ]; then
    source install/setup.bash
  else
    echo -e "${RED}找不到 install/setup.bash，请先执行 build.sh${NC}"
    exit 1
  fi
  
  local config_file
  if [ "$config_type" = "sim" ]; then
    config_file="$(ros2 pkg prefix prime_collected2)/share/prime_collected2/config/prime_controller2_ehr02_half_sim.yaml"
  else
    config_file="$(ros2 pkg prefix prime_collected2)/share/prime_collected2/config/prime_controller2_ehr02_half_real.yaml"
  fi
  
  echo -e "${GREEN}   配置文件: ${config_file}${NC}"
  run_with_log "${log_file}" ros2 launch prime_collected2 param_adj_tools.launch.py \
    param_adj_file:="${config_file}" \
    use_rviz:=${USE_RVIZ}
}

# 清理旧日志（保留最近 N 个）
clean_old_logs() {
  local keep_count=${1:-10}
  local log_count=$(ls -1 "${LOG_DIR}"/*.log 2>/dev/null | wc -l)
  
  if [ "$log_count" -gt "$keep_count" ]; then
    local to_delete=$((log_count - keep_count))
    echo -e "${YELLOW}清理旧日志，保留最近 ${keep_count} 个...${NC}"
    ls -1t "${LOG_DIR}"/*.log | tail -n "$to_delete" | xargs rm -f
    echo -e "${GREEN}已删除 ${to_delete} 个旧日志文件${NC}"
  else
    echo -e "${GREEN}日志文件数量 (${log_count}) 未超过 ${keep_count}，无需清理${NC}"
  fi
}

# RViz 独立启动（仅可视化，不启动控制器）
launch_rviz_only() {
  clear
  echo -e "${GREEN}🖥️ 启动 RViz（远程订阅实机数据）...${NC}"

  export PINO_ROOT="${EHR_THIRD_PARTY:-/eir/lib/ehr_third_party}/pinocchio/install"
  export CMAKE_PREFIX_PATH=$PINO_ROOT:$CMAKE_PREFIX_PATH
  if [ -f install/setup.bash ]; then
    source install/setup.bash
  else
    echo -e "${RED}找不到 install/setup.bash，请先执行 build.sh${NC}"
    exit 1
  fi

  local rviz_info
  if ! rviz_info=$(python3 - "${ROBOT_VARIANT}" <<'PY'
from pathlib import Path
import sys
from ament_index_python.packages import get_package_share_directory

controller_share = Path(get_package_share_directory('prime_collected2'))
sys.path.insert(0, str(controller_share / 'launch'))
from robot_profile import load_robot_profile, profile_path_for_variant
from identity_utils import load_robot_identity, materialize_identity_rviz_config

profile = load_robot_profile(profile_path_for_variant(controller_share, sys.argv[1]))
identity = load_robot_identity(str(controller_share / profile.resources.identity_file),
                               expected_type=profile.robot_type)
description_share = Path(get_package_share_directory(profile.resources.description_package))
print(materialize_identity_rviz_config(description_share / profile.resources.rviz_config,
                                       identity))
print(identity.namespace)
PY
  ); then
    echo -e "${RED}无法加载 ${ROBOT_VARIANT} 的 RViz 或身份配置${NC}"
    return 1
  fi
  local -a rviz_values
  mapfile -t rviz_values <<< "${rviz_info}"
  local rviz_config="${rviz_values[0]}"
  local robot_namespace="${rviz_values[1]}"

  echo -e "${CYAN}  Namespace: ${robot_namespace}${NC}"
  echo -e "${CYAN}  Ctrl+C 退出${NC}"
  echo ""

  ros2 run rviz2 rviz2 -d "$rviz_config" \
    --ros-args \
    -r __ns:="${robot_namespace}" \
    -r /tf:="${robot_namespace}/tf" \
    -r /tf_static:="${robot_namespace}/tf_static"
}

# 列出最近的日志文件
list_logs() {
  echo -e "${CYAN}最近的日志文件:${NC}"
  ls -lht "${LOG_DIR}"/*.log 2>/dev/null | head -10 || echo "  (无日志文件)"
}

print_help() {
  cat <<EOF
EHR21 Half / EHR21G Half Gripper / Half Pro 天行者半身机器人统一控制器启动脚本

用法: ./run.sh [-s|-r|-sg|-rg|-sp|-rp|-ps|-pr] [--rviz-only] [--no-rviz|-n] [--rviz] [--stop] [--status] [--clean] [--logs]
  -s           启动 EHR21 Half 仿真模式
  -r           启动 EHR21 Half 真实机器人模式
  -sg          启动 EHR21G Half Gripper 仿真模式
  -rg          启动 EHR21G Half Gripper 真实机器人模式
  -sp          启动 EHR21 Half Pro 仿真模式
  -rp          启动 EHR21 Half Pro 真实机器人模式
  -ps          启动调参工具（使用 sim 配置）
  -pr          启动调参工具（使用 real 配置）
  --rviz-only  仅启动 RViz；配合 -sg/-rg 选择 EHR21G（参数顺序不限）
  -n,--no-rviz 不启动 RViz
  --rviz       强制启动 RViz
  --stop       停止后台运行的程序
  --status     查看程序运行状态
  --clean [N]  清理旧日志，保留最近 N 个（默认 10）
  --logs       列出最近的日志文件
  -h,--help    显示此帮助

后台运行:
  - 程序使用 setsid 自动后台运行
  - PID 保存到 pid.txt
  - Ctrl+C 退出日志查看，程序继续运行
  - 使用 --stop 停止程序
  - 启动时自动检测并停止已有后台程序

日志功能:
  - 终端日志自动保存到 /eir/log/ctrl_log/
  - latest.log 始终指向本次最新终端日志
  - 故障飞行记录保存到 /eir/log/ctrl_log/data_ring/
  - 文件名格式: {mode}_{YYYYMMDD_HHMMSS}.log

型号配置:
  EHR21 Half:     install/prime_collected2/share/prime_collected2/config/robots/ehr_half.yaml
  EHR21G Half:    install/prime_collected2/share/prime_collected2/config/robots/ehr_half_gripper.yaml
  EHR21 Half Pro: install/prime_collected2/share/prime_collected2/config/robots/ehr_half_pro.yaml

也可直接运行 ./run.sh 进入交互选择。

示例:
  ./run.sh              # 交互式选择模式
  ./run.sh -s           # 仿真 + RViz（默认）后台运行
  ./run.sh -r           # 真机 后台运行
  ./run.sh -sg          # EHR21G 仿真 + RViz 后台运行
  ./run.sh -sg --rviz-only  # 订阅 /ehr21g_half_test，仅启动 RViz
  sudo ./run.sh -rg     # 夹爪版真机 后台运行（需要 root/EtherCAT 权限）
  ./run.sh -sp          # EHR21 Half Pro 仿真 + RViz 后台运行
  ./run.sh -rp          # EHR21 Half Pro 真机后台运行
  ./run.sh --status     # 查看运行状态
  ./run.sh --stop       # 停止后台程序
  ./run.sh --logs       # 查看最近日志
  ./run.sh --clean 5    # 清理旧日志，保留最近 5 个
EOF
}

USE_RVIZ=true  # 将在解析后按模式重设
RVIZ_ONLY=false
ROBOT_VARIANT="ehr_half"
ROBOT_DISPLAY="EHR21 Half"

# 参数处理
if [ $# -eq 0 ]; then
  echo -e "${YELLOW}进入交互模式 (直接回车采用默认)${NC}"
  read -rp $'选择模式：\n[R]eal / [s]im (默认: Real) > ' mode
  if [ -z "$mode" ]; then mode="r"; fi
  case "$mode" in
    r|R)
      MODE="real"
      USE_RVIZ=false  # 实机默认不启
      ;;
    s|S)
      MODE="sim"
      USE_RVIZ=true   # 仿真默认启
      ;;
    *)
      echo -e "${RED}无效输入: $mode${NC}"; exit 1 ;;
  esac
  # 额外是否覆盖RViz：仿真默认开启 -> [Y/n]，实机默认关闭 -> [y/N]
  if [ "$MODE" = "sim" ]; then
    read -rp "是否启动RViz? [Y/n]: " rvsel
  else
    read -rp "是否启动RViz? [y/N]: " rvsel
  fi
  if [ -n "$rvsel" ]; then
    case "$rvsel" in
      y|Y) USE_RVIZ=true ;;
      n|N) USE_RVIZ=false ;;
    esac
  fi
  if [ "$MODE" = "real" ]; then
    launch_real
  else
    launch_sim
  fi
  exit 0
fi

POSITIONAL=()
CLEAN_COUNT=""
while [ $# -gt 0 ]; do
  case "$1" in
    -s) MODE="sim"; ROBOT_VARIANT="ehr_half"; ROBOT_DISPLAY="EHR21 Half"; shift ;;
    -r) MODE="real"; ROBOT_VARIANT="ehr_half"; ROBOT_DISPLAY="EHR21 Half"; shift ;;
    -sg|--gripper-sim) MODE="sim"; ROBOT_VARIANT="ehr_half_gripper"; ROBOT_DISPLAY="EHR21G Half Gripper"; shift ;;
    -rg|--gripper-real) MODE="real"; ROBOT_VARIANT="ehr_half_gripper"; ROBOT_DISPLAY="EHR21G Half Gripper"; shift ;;
    -sp) MODE="sim"; ROBOT_VARIANT="ehr_half_pro"; ROBOT_DISPLAY="EHR21 Half Pro"; shift ;;
    -rp) MODE="real"; ROBOT_VARIANT="ehr_half_pro"; ROBOT_DISPLAY="EHR21 Half Pro"; shift ;;
    -ps) MODE="param_sim"; shift ;;
    -pr) MODE="param_real"; shift ;;
    -n|--no-rviz) USE_RVIZ=false; shift ;;
    --rviz) FORCE_RVIZ=true; shift ;;
    --stop) MODE="stop"; shift ;;
    --status) MODE="status"; shift ;;
    --clean)
      MODE="clean"
      shift
      # 检查下一个参数是否是数字
      if [[ $1 =~ ^[0-9]+$ ]]; then
        CLEAN_COUNT=$1
        shift
      else
        CLEAN_COUNT=10
      fi
      ;;
    -v|--rviz-only) RVIZ_ONLY=true; shift ;;
    --logs) MODE="logs"; shift ;;
    -h|--help) print_help; exit 0 ;;
    *) POSITIONAL+=("$1"); shift ;;
  esac
done
set -- "${POSITIONAL[@]}"

# 处理控制命令
if [ "$MODE" = "stop" ]; then
  stop_program
  exit 0
fi

if [ "$MODE" = "status" ]; then
  check_status
  exit 0
fi

# 处理日志相关命令
if [ "$MODE" = "clean" ]; then
  clean_old_logs "$CLEAN_COUNT"
  exit 0
fi

if [ "$RVIZ_ONLY" = "true" ]; then
  launch_rviz_only
  exit $?
fi

if [ "$MODE" = "logs" ]; then
  list_logs
  exit 0
fi

if [ -z "$MODE" ]; then
  echo -e "${RED}未指定模式 (-s/-r/-sg/-rg/-sp/-rp/-ps/-pr)，使用 -h 查看帮助${NC}"; exit 1
fi

# 按模式设置默认RViz并启动
case "$MODE" in
  sim)
    [ -z "$FORCE_RVIZ" ] && [ "$USE_RVIZ" = "true" ] && USE_RVIZ=true
    [ -z "$FORCE_RVIZ" ] && [ "$USE_RVIZ" = "false" ] && USE_RVIZ=false
    [ "$FORCE_RVIZ" = "true" ] && USE_RVIZ=true
    launch_sim
    ;;
  real)
    # 实机默认false，除非 --rviz
    if [ "$FORCE_RVIZ" = "true" ]; then
      USE_RVIZ=true
    else
      USE_RVIZ=false
    fi
    launch_real
    ;;
  param_sim)
    # 调参工具默认启动RViz
    if [ "$USE_RVIZ" = "false" ]; then
      USE_RVIZ=false
    else
      USE_RVIZ=true
    fi
    [ "$FORCE_RVIZ" = "true" ] && USE_RVIZ=true
    launch_param_adj "sim"
    ;;
  param_real)
    # 调参工具默认启动RViz
    if [ "$USE_RVIZ" = "false" ]; then
      USE_RVIZ=false
    else
      USE_RVIZ=true
    fi
    [ "$FORCE_RVIZ" = "true" ] && USE_RVIZ=true
    launch_param_adj "real"
    ;;
esac
