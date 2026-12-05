const path=require('node:path');
const be=path.resolve(__dirname,'../../..','BE');
const {ApiExceptionFilter}=require(path.join(be,'src/common/filters/api-exception.filter.ts'));
const original=ApiExceptionFilter.prototype.catch;
ApiExceptionFilter.prototype.catch=function(error,host){
  const column=String(error.message||'').match(/^Unknown column '([\w.]+)'/);
  console.error(JSON.stringify({event:'isolated.exception',name:error.name,code:error.code,
    column:column?column[1]:undefined,frames:String(error.stack||'').split('\n').slice(1,6)}));
  return original.call(this,error,host);
};
