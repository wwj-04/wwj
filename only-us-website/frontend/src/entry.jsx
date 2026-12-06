import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/eb-garamond/500.css';
import '@fontsource/eb-garamond/500-italic.css';
import '@fontsource/noto-serif-sc/700.css';

const syncPageActivity = () => {
  document.documentElement.toggleAttribute('data-page-hidden', document.hidden);
};

syncPageActivity();
document.addEventListener('visibilitychange', syncPageActivity, { passive: true });

void import('./main.jsx');
