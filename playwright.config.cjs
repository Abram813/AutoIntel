module.exports={
 testDir:'e2e',workers:1,timeout:60000,
 use:{viewport:{width:1440,height:960},headless:true,launchOptions:{args:['--single-process','--no-zygote','--disable-dev-shm-usage']}},
 reporter:'list',
}
