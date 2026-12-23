/** 시연 모드: 공개 배포용. 녹화를 재생하고 명령은 흉내만 낸다 (SPEC F13, DESIGN 5.6). */
export const DEMO = import.meta.env.MODE === 'demo'
export const DEMO_BASE = '/demo'
