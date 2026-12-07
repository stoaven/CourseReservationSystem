// 座位号展示规则：8+（八人单桨有舵手）的第 9 位是舵手位，展示为 cox；
// 其余艇型/座位展示为 #N。
function seatLabel(seatNo, typeCode) {
  if (seatNo === null || seatNo === undefined || seatNo === '') {
    return '';
  }
  if (String(typeCode) === '8+' && Number(seatNo) === 9) {
    return 'cox';
  }
  return '#' + seatNo;
}

module.exports = {
  seatLabel: seatLabel
};
