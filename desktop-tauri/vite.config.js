import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': {
        target: process.env.DISPATCH_DEV_ORIGIN || 'http://127.0.0.1:8765',
        changeOrigin: true,
        configure(proxy) {
          proxy.on('proxyReq', request => {
            if (request.hasHeader('origin')) {
              request.setHeader('origin', 'http://' + request.getHeader('host'));
            }
          });
        },
      },
    },
  },
});
