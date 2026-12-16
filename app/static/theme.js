'use strict';
const themeButton = document.getElementById('theme');
function theme(value) {
  document.documentElement.dataset.theme = value;
  themeButton.textContent = value === 'dark' ? 'پوستهٔ روشن' : 'پوستهٔ تیره';
}
theme(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
themeButton.onclick = () => {
  theme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  localStorage.setItem('theme', document.documentElement.dataset.theme);
};
