import { createApp } from 'vue';
import App from './App.vue';
import { router } from './router.ts';
import { loadAppearance, applyAppearance } from './appearance.ts';
import './m1.css';
import './m2.css';
import './m3.css';
import './appearance.css';
try{applyAppearance(loadAppearance(window.localStorage))}
catch{applyAppearance('a')}
createApp(App).use(router).mount('#app');
