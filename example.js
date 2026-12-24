'use strict'
const {begin,capture}=require('./core')
function checkout(files,kind='separate') {
  const s=begin(files)
  const first=files['pricing.py'].replace('return 0\n','return 50 if coupon else 0\n').replace('>= 500','> 500')
  const next=kind==='separate'?first.replace('if free','if member or free'):
    first.replace('subtotal > 500',kind==='overlap'?'member or subtotal > 500':'member or subtotal >= 501')
  capture(s,{...files,'pricing.py':first},'Example request').origin='AI · fixture'
  capture(s,{...files,'pricing.py':next},'Later feature').origin='Human · fixture'
  s.example=true
  return s
}
module.exports={checkout}
