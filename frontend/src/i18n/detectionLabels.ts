import type { MessageKey } from './messages/default';
import type { TFunction } from './index';

const DETECTION_CLASS_KEYS: Record<string, MessageKey> = {
  accu: 'detection.class.accu',
  baggage: 'detection.baggage',
  aerosol: 'detection.class.aerosol',
  alkohol: 'detection.class.alkohol',
  'bor portable': 'detection.class.borPortable',
  'cairan non msds': 'detection.class.cairanNonMsds',
  cat: 'detection.class.cat',
  catridge: 'detection.class.catridge',
  'electronic device': 'detection.class.electronicDevice',
  freon: 'detection.class.freon',
  handphone: 'detection.class.handphone',
  kapasitor: 'detection.class.kapasitor',
  'korek api zippo': 'detection.class.korekApiZippo',
  laptop: 'detection.class.laptop',
  lem: 'detection.class.lem',
  'live animal': 'detection.class.liveAnimal',
  medicine: 'detection.class.medicine',
  oli: 'detection.class.oli',
  parfume: 'detection.class.parfume',
  pembersih: 'detection.class.pembersih',
  petasan: 'detection.class.petasan',
  'power bank': 'detection.class.powerBank',
  pupuk: 'detection.class.pupuk',
  rokok: 'detection.class.rokok',
  senapan: 'detection.class.senapan',
  serbuk: 'detection.class.serbuk',
  tabung: 'detection.class.tabung',
  tanaman: 'detection.class.tanaman',
  tinta: 'detection.class.tinta',
};

export function translateDetectionClass(className: string, t: TFunction): string {
  const key = DETECTION_CLASS_KEYS[className.trim().toLowerCase()];
  return key ? t(key) : className;
}
