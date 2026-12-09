import { useEffect, useState } from 'react';
import { apiFetchJson } from '../../../lib/api';
import { useAppStore } from '../../../stores/useAppStore';
import { DeviceInfo } from '../types';

interface ConfigPayload {
  device_info?: DeviceInfo & { pic_name?: string | null };
}

export function useDeviceInfo() {
  const [deviceInfo, setDeviceInfo] = useState<DeviceInfo | null>(null);
  const { setPicName, clearPicName } = useAppStore();

  useEffect(() => {
    apiFetchJson<ConfigPayload>('/api/config')
      .then((data) => {
        if (data.device_info) {
          setDeviceInfo({
            hub_name: data.device_info.hub_name,
            machine_id: data.device_info.machine_id,
          });
          if (data.device_info.pic_name) {
            setPicName(data.device_info.pic_name);
          } else {
            clearPicName();
          }
        }
      })
      .catch((err) => console.error('Failed to fetch device info', err));
  }, [setPicName, clearPicName]);

  return deviceInfo;
}
