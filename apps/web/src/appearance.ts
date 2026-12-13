export const appearances = [
  { id: 'a', name: '墨绿账簿' },
  { id: 'd', name: '曜石黑' },
  { id: 'b', name: '云白' },
  { id: 'c', name: '晴日橙' },
] as const;
export type Appearance = typeof appearances[number]['id'];

export function resolveAppearance(value: string | null | undefined): Appearance {
  return appearances.find(theme => theme.id === value)?.id ?? 'a';
}
export interface AppearanceStorage {
  getItem(key:string):string|null;
  setItem(key:string,value:string):void;
}
export const APPEARANCE_STORAGE_KEY='heji.interface';

export function loadAppearance(storage?:AppearanceStorage):Appearance{
  try{
    return resolveAppearance(storage?.getItem(APPEARANCE_STORAGE_KEY));
  }
  catch{return 'a'}
}

export function saveAppearance(value:Appearance,storage?:AppearanceStorage):boolean{
  if(!storage)return false;
  try{storage.setItem(APPEARANCE_STORAGE_KEY,value);return true}
  catch{return false}
}
