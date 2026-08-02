import os
import sys
import time
import csv
import psutil

try:
    import GPUtil
except ImportError:
    GPUtil = None
    print("GPUtil package not found. GPU/VRAM monitoring will be disabled. Install via 'pip install gputil'")

def get_gpu_stats():
    if GPUtil is None:
        return "N/A", "N/A"
    try:
        gpus = GPUtil.getGPUs()
        if not gpus:
            return 0.0, 0.0
        # Average stats if multiple GPUs, or just first GPU
        gpu_load = gpus[0].load * 100.0  # load is 0 to 1
        gpu_vram = gpus[0].memoryUtil * 100.0  # memoryUtil is 0 to 1
        return round(gpu_load, 1), round(gpu_vram, 1)
    except Exception as e:
        return "Error", "Error"

def main():
    csv_file = "resource_log.csv"
    file_exists = os.path.exists(csv_file)
    
    print(f"Starting Resource Monitor. Logging to {csv_file} every 5 seconds...")
    print("Press Ctrl+C to stop.")
    
    with open(csv_file, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Timestamp", "CPU_Util_%", "RAM_Util_%", "GPU_Util_%", "VRAM_Util_%"])
            
        try:
            while True:
                timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                
                # CPU and RAM
                cpu_util = psutil.cpu_percent(interval=None)
                ram_util = psutil.virtual_memory().percent
                
                # GPU and VRAM
                gpu_util, vram_util = get_gpu_stats()
                
                # Write to CSV
                writer.writerow([timestamp, cpu_util, ram_util, gpu_util, vram_util])
                f.flush()  # force write to disk
                
                print(f"[{timestamp}] CPU: {cpu_util}%, RAM: {ram_util}%, GPU: {gpu_util}%, VRAM: {vram_util}%")
                
                time.sleep(5)
                
        except KeyboardInterrupt:
            print("\nResource monitoring stopped.")

if __name__ == "__main__":
    main()
