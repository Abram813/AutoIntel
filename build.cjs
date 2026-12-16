const esbuild=require('esbuild');
const fs=require('node:fs');
fs.mkdirSync('dist/assets',{recursive:true});
esbuild.buildSync({entryPoints:['web/src/main.tsx'],bundle:true,minify:true,format:'esm',outdir:'dist/assets',entryNames:'app',loader:{'.css':'css'}});
fs.copyFileSync('web/index.html','dist/index.html');
